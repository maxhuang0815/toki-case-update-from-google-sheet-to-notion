#!/usr/bin/env python3
"""
同步公司 Google Sheet 中屬於自己的案子到 Notion 資料庫。

需求：
- Google Sheet 欄位：主攝、合約編號（用來判斷是否為自己的案子以及唯一識別）
- Notion 資料庫欄位：合約（建議設為 Title，內容為合約編號）

執行前需準備：
- credentials.json：Google OAuth 憑證（下載後放在本資料夾）
- NOTION_TOKEN、NOTION_DATABASE_ID：放在 .env 或環境變數
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import requests
from dotenv import load_dotenv

# Python 3.9 的標準庫沒有 packages_distributions，先用 backport 補上給 google 套件使用。
try:
    import importlib.metadata as _stdlib_metadata
    from importlib_metadata import packages_distributions as _pd  # type: ignore

    if not hasattr(_stdlib_metadata, "packages_distributions"):
        _stdlib_metadata.packages_distributions = _pd  # type: ignore[attr-defined]
except Exception:
    pass

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

DEFAULT_SPREADSHEET_ID = "1Ky18_KlXYgDSADmsQzprlFTJ4UOb78_EJ2RtRoWTHwg"
PHOTOGRAPHER_COLUMN = "主攝"
CONTRACT_COLUMN = "合約編號"
DATE_COLUMN = "婚期"  # 可透過環境變數覆寫
NOTION_CONTRACT_PROPERTY = "合約"
DEFAULT_PHOTOGRAPHER_NAME = "Max"
HEADER_ROW_INDEX = 3  # 第 3 列是欄位名稱
DEFAULT_TZ = "Asia/Taipei"


def load_env() -> None:
    load_dotenv()


# ---- 日期處理 -------------------------------------------------------------


def extract_row_date(row: Dict[str, str], date_column: str) -> Optional[date]:
    """取得列的日期，優先用指定欄位，失敗再從合約編號猜測 8 碼日期。"""
    value = row.get(date_column, "") or ""
    parsed = parse_date_string(value)
    if parsed:
        return parsed

    contract = row.get(CONTRACT_COLUMN, "") or ""
    guessed = guess_date_from_contract(contract)
    return guessed


def parse_date_string(value: str) -> Optional[date]:
    value = value.strip()
    if not value:
        return None

    patterns = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%Y%m%d",
    ]
    for fmt in patterns:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def guess_date_from_contract(contract: str) -> Optional[date]:
    # 抓連續 8 碼且以 20 開頭的字串當作 YYYYMMDD
    match = re.search(r"(20\d{6})", contract)
    if not match:
        return None
    return parse_date_string(match.group(1))


def today_in_tz(tz_name: str) -> date:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo(tz_name)).date()
        except Exception:
            pass
    return datetime.now().date()


def get_google_credentials() -> Credentials:
    """Load or create OAuth credentials for Google Sheets."""
    token_path = Path("token.json")
    creds: Optional[Credentials] = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not Path("credentials.json").exists():
                sys.exit("缺少 credentials.json，請先在 Google Cloud 下載並放在本資料夾。")
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = authorize_with_fallback(flow)
        token_path.write_text(creds.to_json())

    return creds


def authorize_with_fallback(flow: InstalledAppFlow) -> Credentials:
    """Try local server auth; if not permitted, fall back to paste-the-code flow."""
    try:
        return flow.run_local_server(port=0)
    except PermissionError:
        # 部分環境無法開本地端回呼，改用命令列授權。
        auth_url, _ = flow.authorization_url(prompt="consent")
        print("\n無法開本地端授權伺服器，改用命令列授權。")
        print("請在瀏覽器開啟以下網址登入並授權，完成後把驗證碼貼回來：\n")
        print(auth_url)
        code = input("\n請輸入驗證碼： ").strip()
        flow.fetch_token(code=code)
        if not flow.credentials or not flow.credentials.valid:
            sys.exit("授權失敗，請再試一次。")
        return flow.credentials


def get_sheet_values(spreadsheet_id: str) -> List[Dict[str, str]]:
    """Return rows as list of dicts using header row."""
    creds = get_google_credentials()
    service = build("sheets", "v4", credentials=creds)

    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    sheets = meta.get("sheets", [])
    if not sheets:
        return []

    sheet_name = sheets[0]["properties"]["title"]
    start_row = HEADER_ROW_INDEX
    range_notation = f"{sheet_name}!A{start_row}:Z"

    result = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=range_notation)
        .execute()
    )
    values = result.get("values", [])
    if not values:
        return []

    headers = [h.strip() for h in values[0]]
    rows = []
    for raw in values[1:]:
        row = {headers[i]: raw[i].strip() if i < len(raw) else "" for i in range(len(headers))}
        rows.append(row)
    return rows


def filter_my_rows(
    rows: Iterable[Dict[str, str]],
    name: str,
    date_column: str,
    tz_name: str,
) -> List[Dict[str, str]]:
    """Keep rows where 主攝 matches,有合約編號，且日期 >= 今天."""
    needle = name.lower()
    filtered = []
    today = today_in_tz(tz_name)

    for row in rows:
        photographer = row.get(PHOTOGRAPHER_COLUMN, "")
        contract = row.get(CONTRACT_COLUMN, "")
        if not contract:
            continue
        if not isinstance(photographer, str) or needle not in photographer.lower():
            continue

        row_dt = extract_row_date(row, date_column)
        if row_dt and row_dt < today:
            continue

        filtered.append(row)
    return filtered


def notion_headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }


def find_notion_page_id(
    database_id: str, contract_number: str, token: str, prop: str = NOTION_CONTRACT_PROPERTY
) -> Optional[str]:
    """Query Notion database for a page with the given contract number."""
    payload = {"filter": {"property": prop, "title": {"equals": contract_number}}}
    resp = requests.post(
        f"https://api.notion.com/v1/databases/{database_id}/query",
        headers=notion_headers(token),
        data=json.dumps(payload),
        timeout=30,
    )
    if resp.status_code != 200:
        print(f"查詢 Notion 失敗: {resp.status_code} {resp.text}")
        return None
    results = resp.json().get("results", [])
    return results[0]["id"] if results else None


def build_notion_properties(contract_number: str, prop: str = NOTION_CONTRACT_PROPERTY) -> Dict[str, dict]:
    return {prop: {"title": [{"text": {"content": contract_number}}]}}


def update_notion_page(page_id: str, properties: Dict[str, dict], token: str) -> None:
    resp = requests.patch(
        f"https://api.notion.com/v1/pages/{page_id}",
        headers=notion_headers(token),
        data=json.dumps({"properties": properties}),
        timeout=30,
    )
    if resp.status_code != 200:
        print(f"更新 Notion 失敗: {resp.status_code} {resp.text}")


def create_notion_page(database_id: str, properties: Dict[str, dict], token: str) -> Optional[str]:
    resp = requests.post(
        "https://api.notion.com/v1/pages",
        headers=notion_headers(token),
        data=json.dumps({"parent": {"database_id": database_id}, "properties": properties}),
        timeout=30,
    )
    if resp.status_code != 200:
        print(f"新增 Notion 失敗: {resp.status_code} {resp.text}")
        return None
    return resp.json().get("id")


def append_note(page_id: str, note_text: str, token: str) -> None:
    """在頁面內容後面附加文字備註（不覆蓋既有內容）。"""
    if not page_id:
        return

    last_note = fetch_last_note_text(page_id, token)
    if last_note and normalize_note(last_note) == normalize_note(note_text):
        return

    chunks = chunk_text(note_text, 1800)
    children = [
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]},
        }
        for chunk in chunks
    ]
    resp = requests.patch(
        f"https://api.notion.com/v1/blocks/{page_id}/children",
        headers=notion_headers(token),
        data=json.dumps({"children": children}),
        timeout=30,
    )
    if resp.status_code not in (200, 202):
        print(f"備註寫入失敗: {resp.status_code} {resp.text}")


def chunk_text(text: str, size: int) -> List[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


def build_note_text(row: Dict[str, str], tz_name: str) -> str:
    now_str = datetime_in_tz(tz_name).strftime("%Y-%m-%d %H:%M")
    lines = [f"同步時間：{now_str}"]
    for k, v in row.items():
        if isinstance(v, str) and v.strip():
            lines.append(f"{k}: {v.strip()}")
    return "\n".join(lines)


def fetch_last_note_text(page_id: str, token: str) -> Optional[str]:
    """抓取頁面最後一段以『同步時間：』開頭的備註文字，用於避免重複附加。"""
    resp = requests.get(
        f"https://api.notion.com/v1/blocks/{page_id}/children",
        headers=notion_headers(token),
        params={"page_size": 100},
        timeout=30,
    )
    if resp.status_code != 200:
        return None

    results = resp.json().get("results", [])
    collected: List[str] = []
    for block in reversed(results):
        if block.get("type") != "paragraph":
            continue
        rich = block.get("paragraph", {}).get("rich_text", [])
        text = "".join([item.get("plain_text", "") for item in rich])
        collected.append(text)
        if text.startswith("同步時間："):
            collected.reverse()
            return "\n".join(collected)
    return None


def normalize_note(text: str) -> str:
    """去除同步時間行後比較，避免時間變動造成重複附加。"""
    lines = []
    for line in text.splitlines():
        if line.startswith("同步時間："):
            continue
        lines.append(line.strip())
    # 移除空行後比對
    return "\n".join([ln for ln in lines if ln])


def sync() -> None:
    load_env()

    spreadsheet_id = os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID", DEFAULT_SPREADSHEET_ID)
    notion_db_id = os.getenv("NOTION_DATABASE_ID")
    notion_token = os.getenv("NOTION_TOKEN")
    photographer_name = os.getenv("PHOTOGRAPHER_NAME", DEFAULT_PHOTOGRAPHER_NAME)
    notion_prop = os.getenv("NOTION_CONTRACT_PROPERTY", NOTION_CONTRACT_PROPERTY)
    date_column = os.getenv("DATE_COLUMN", DATE_COLUMN)
    tz_name = os.getenv("TIMEZONE", DEFAULT_TZ)

    if not notion_db_id or not notion_token:
        sys.exit("請設定 NOTION_TOKEN 與 NOTION_DATABASE_ID。")

    rows = get_sheet_values(spreadsheet_id)
    mine = filter_my_rows(rows, photographer_name, date_column, tz_name)
    mine = sorted(
        mine,
        key=lambda r: (
            extract_row_date(r, date_column) or date.max,
            r.get(CONTRACT_COLUMN, ""),
        ),
        reverse=True,  # 由近到遠處理，避免新增順序顛倒
    )

    if not mine:
        print("找不到符合的案子。")
        return

    for row in mine:
        contract_number = row.get(CONTRACT_COLUMN, "")
        if not contract_number:
            continue

        properties = build_notion_properties(contract_number, prop=notion_prop)
        page_id = find_notion_page_id(notion_db_id, contract_number, notion_token, prop=notion_prop)

        if page_id:
            update_notion_page(page_id, properties, notion_token)
            print(f"更新：{contract_number}")
        else:
            page_id = create_notion_page(notion_db_id, properties, notion_token)
            print(f"新增：{contract_number}")

        note_text = build_note_text(row, tz_name)
        append_note(page_id or "", note_text, notion_token)


def extract_row_date(row: Dict[str, str], date_column: str) -> Optional[date]:
    """取得列的日期，優先用指定欄位，失敗再從合約編號猜測 8 碼日期。"""
    value = row.get(date_column, "") or ""
    parsed = parse_date_string(value)
    if parsed:
        return parsed

    contract = row.get(CONTRACT_COLUMN, "") or ""
    guessed = guess_date_from_contract(contract)
    return guessed


def parse_date_string(value: str) -> Optional[date]:
    value = value.strip()
    if not value:
        return None

    patterns = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%Y%m%d",
    ]
    for fmt in patterns:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def guess_date_from_contract(contract: str) -> Optional[date]:
    # 抓連續 8 碼且以 20 開頭的字串當作 YYYYMMDD
    match = re.search(r"(20\d{6})", contract)
    if not match:
        return None
    return parse_date_string(match.group(1))


def today_in_tz(tz_name: str) -> date:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo(tz_name)).date()
        except Exception:
            pass
    return datetime.now().date()


def datetime_in_tz(tz_name: str) -> datetime:
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo(tz_name))
        except Exception:
            pass
    return datetime.now()


if __name__ == "__main__":
    sync()
