from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

import requests
from markdownify import markdownify as md

from app.config import get_config
from app.db import get_db
from app.errors import AuthError, NetworkError
from app.repositories.crawl_state_repo import CrawlStateRepository
from app.repositories.download_queue_repo import DownloadQueueRepository
from app.repositories.run_repo import RunRepository
from app.repositories.search_repo import SearchResultRepository

run_repo = RunRepository()
search_repo = SearchResultRepository()
crawl_state_repo = CrawlStateRepository()
download_queue_repo = DownloadQueueRepository()
config = get_config()


class QianlimaSession:
    def __init__(self, raw_cookie: str, logger):
        self.session = requests.Session()
        self.base_url = "https://qiye.qianlima.com/new_qd_yfbsite/api"
        self.raw_cookie = raw_cookie
        self.logger = logger
        self.open_id = ""

        self.session.headers.update(
            {
                "accept": "application/json, text/plain, */*",
                "accept-language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
                "authorization": f"Bearer {self._extract_token(raw_cookie)}",
                "sec-ch-ua": '"Not(A:Brand";v="8", "Chromium";v="144", "Microsoft Edge";v="144"',
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"',
                "sec-fetch-dest": "empty",
                "sec-fetch-mode": "cors",
                "sec-fetch-site": "same-origin",
                "cookie": raw_cookie,
                "Referer": "https://qiye.qianlima.com/new_qd_yfbsite/",
            }
        )

        user_info = self.get_user_info()
        if user_info:
            self.open_id = user_info.get("openId", "")
            self.logger.info("Fetched openId: %s", self.open_id)
        else:
            self.logger.warning("Failed to fetch user info. Cookie may be invalid.")

    @staticmethod
    def _extract_token(cookie: str) -> str:
        parts = cookie.split("; ")
        for part in parts:
            if part.startswith("Admin-Token="):
                return part.split("=", 1)[1]
        return ""

    def _request(self, endpoint: str, params: Dict[str, Any], error_msg: str) -> Optional[Dict]:
        url = f"{self.base_url}/{endpoint}"
        max_retries = config.http_max_retries
        timeout = config.http_timeout_seconds
        backoff = config.http_backoff_seconds
        for attempt in range(1, max_retries + 1):
            try:
                response = self.session.get(url, params=params, timeout=timeout)
                if response.status_code == 401:
                    self.logger.warning("%s: Cookie invalid (401)", error_msg)
                    raise AuthError("cookie invalid or expired")
                response.raise_for_status()
                data = response.json()
                if data.get("code") != 200:
                    self.logger.warning("%s: %s", error_msg, data.get("msg", "unknown error"))
                    return None
                return data.get("data", None)
            except requests.exceptions.RequestException as exc:
                if attempt >= max_retries:
                    self.logger.error("%s: %s", error_msg, exc)
                    raise NetworkError(str(exc))
                wait_s = backoff * (2 ** (attempt - 1))
                self.logger.warning("%s: retry %s/%s in %.2fs due to %s", error_msg, attempt, max_retries, wait_s, exc)
                time.sleep(wait_s)
        return None

    def get_user_info(self) -> Optional[Dict]:
        return self._request("system/members", {}, "Failed to get user info")

    def get_user_phone(self) -> str | None:
        return self._request("perfectPhone/getPhone", {}, "Failed to get user phone")

    def get_user_email(self) -> str | None:
        return self._request("bind/getEmail", {}, "Failed to get user email")

    def search(
        self,
        keyword: str,
        page_size: int = 30,
        page_num: int = 1,
        area_ids: str = "",
        time_option: int = 4,
        search_type: int = 1,
        filter_condition: int = 1,
        info_type: str = "",
        notice_segment_type: str = "",
    ) -> Optional[Dict]:
        params = {
            "pageSize": page_size,
            "pageNum": page_num,
            "pageFrom": "zhongbiao",
            "keyword": keyword,
            "queryType": "",
            "offSet": "",
            "viewMonitor": "false",
            "areaIds": area_ids,
            "keywords": "",
            "timeOption": time_option,
            "filterCondition": filter_condition,
            "searchType": search_type,
            "infoType": info_type,
            "defTimeFlag": 0,
            "noticeSegmentType": notice_segment_type,
        }
        result = self._request("search", params, "Search failed")
        # 遍历result.resultList把title中的html标签去标，仅仅保留文本
        if result.get("resultList"):
            for item in result["resultList"]:
                if "title" in item:
                    title = re.sub(r"<[^>]+>", "", item["title"])
                    item["title"] = title
        return result

    def get_zbdetail(self, content_id: str, area_id: str = "") -> Optional[Dict]:
        params = {"contentId": content_id, "pageFrom": "zhongbiao", "areaId": area_id, "openid": self.open_id}
        return self._request("subZhaobiao/zbDetail", params, "Get detail failed")

    def download_file(self, file_url: str, save_path: str) -> bool:
        max_retries = config.http_max_retries
        timeout = config.http_timeout_seconds
        backoff = config.http_backoff_seconds
        for attempt in range(1, max_retries + 1):
            try:
                response = self.session.get(file_url, stream=True, timeout=timeout)
                response.raise_for_status()
                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                with open(save_path, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            handle.write(chunk)
                self.logger.info("Downloaded: %s", save_path)
                return True
            except Exception as exc:
                if attempt >= max_retries:
                    self.logger.error("Download failed %s: %s", file_url, exc)
                    return False
                wait_s = backoff * (2 ** (attempt - 1))
                self.logger.warning("Download retry %s/%s in %.2fs for %s", attempt, max_retries, wait_s, file_url)
                time.sleep(wait_s)
        return False

    def close(self) -> None:
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False


class QianlimaCrawler:
    def __init__(self, output_dir: str, download_root: str, logger):
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.download_root = Path(download_root).expanduser().resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger

    def _get_existing_ids(self, task_id: int, keyword: str) -> Set[str]:
        with get_db() as conn:
            return search_repo.list_content_ids(conn, task_id, keyword)

    def search_with_incremental(
        self,
        session: QianlimaSession,
        task_id: int,
        keyword: str,
        page_size: int = 30,
        area_ids: str = "",
        time_option: int = 4,
        search_type: int = 1,
        filter_condition: int = 1,
        info_type: str = "",
        notice_segment_type: str = "",
        stop_checker=None,
    ) -> List[Dict]:
        existing_ids = self._get_existing_ids(task_id, keyword)
        self.logger.info("Existing records: %s", len(existing_ids))

        all_new_results: List[Dict[str, Any]] = []
        first_page = session.search(
            keyword,
            page_size=page_size,
            page_num=1,
            area_ids=area_ids,
            time_option=time_option,
            search_type=search_type,
            filter_condition=filter_condition,
            info_type=info_type,
            notice_segment_type=notice_segment_type,
        )
        if not first_page:
            self.logger.error("Search failed for keyword: %s", keyword)
            return []

        data = first_page
        total_count = data.get("count", 0)
        result_list = data.get("resultList", [])

        self.logger.info("Keyword %s has %s results", keyword, total_count)

        page_has_duplicate = False
        page_new_results = []
        for result in result_list:
            content_id = str(result.get("contentId", ""))
            if content_id in existing_ids:
                page_has_duplicate = True
                self.logger.info("Duplicate ID on page 1: %s", content_id)
                break
            page_new_results.append(result)

        all_new_results.extend(page_new_results)
        if page_has_duplicate:
            return all_new_results

        total_pages = (total_count + page_size - 1) // page_size
        for page_num in range(2, total_pages + 1):
            if stop_checker and stop_checker():
                self.logger.info("Stop requested during search. Exiting.")
                break
            self.logger.info("Fetching page %s/%s", page_num, total_pages)
            page_data = session.search(
                keyword,
                page_size=page_size,
                page_num=page_num,
                area_ids=area_ids,
                time_option=time_option,
                search_type=search_type,
                filter_condition=filter_condition,
                info_type=info_type,
                notice_segment_type=notice_segment_type,
            )
            if not page_data:
                self.logger.warning("Failed to fetch page %s", page_num)
                break

            result_list = page_data.get("resultList", [])
            page_has_duplicate = False
            page_new_results = []
            for result in result_list:
                content_id = str(result.get("contentId", ""))
                if content_id in existing_ids:
                    page_has_duplicate = True
                    self.logger.info("Duplicate ID on page %s: %s", page_num, content_id)
                    break
                page_new_results.append(result)

            all_new_results.extend(page_new_results)
            if page_has_duplicate:
                break

        self.logger.info("Incremental search got %s new records", len(all_new_results))
        return all_new_results

    def download_detail(
        self,
        session: QianlimaSession,
        task_id: int,
        run_id: int,
        content_id: str,
        area_id: str = "",
        stop_checker=None,
    ) -> bool:
        if stop_checker and stop_checker():
            return False

        detail_state = _get_detail_state(task_id, content_id)
        folder_name = detail_state.get("folder_name") if detail_state else ""

        attachment_rows = _list_attachments(task_id, content_id)
        need_fetch = (
            not detail_state
            or not (detail_state.get("detail_done") and detail_state.get("md_done"))
            or not attachment_rows
        )

        detail_data = None
        if need_fetch or not attachment_rows:
            detail = session.get_zbdetail(content_id, area_id)
            if not detail:
                self.logger.error("Detail fetch failed: contentId=%s", content_id)
                return False
            detail_data = detail
            summary = detail_data.get("summary", {})
            item_no = summary.get("itemNo")
            if item_no:
                item_no = str(item_no).strip()
            folder_name = item_no if item_no else f"cid_{content_id}"
            _upsert_detail_state(task_id, content_id, area_id, folder_name, detail_done=0, md_done=0)
        else:
            detail_data = None

        folder_path = self.output_dir / (folder_name or f"cid_{content_id}")
        folder_path.mkdir(exist_ok=True)

        if need_fetch and detail_data is not None:
            detail_file = folder_path / f"{content_id}_detail.json"
            with open(detail_file, "w", encoding="utf-8") as handle:
                json.dump(detail_data, handle, ensure_ascii=False, indent=2)
            self.logger.info("Saved detail: %s", detail_file)
            content = detail_data.get("content", "").replace('\\\\"', '"').replace("\\\\n", "\\n")
            content_type = detail_data.get("type") or ""
            if content:
                md_content = md(content, heading_style="ATX")
                md_file = folder_path / f"{content_id}-{content_type}.md"
                with open(md_file, "w", encoding="utf-8") as handle:
                    handle.write(md_content)
                self.logger.info("Saved markdown: %s", md_file)
                _upsert_detail_state(task_id, content_id, area_id, folder_name, detail_done=1, md_done=1)
            else:
                _upsert_detail_state(task_id, content_id, area_id, folder_name, detail_done=1, md_done=1)
            _upsert_downloaded_item(task_id, content_id, detail_data, folder_name)
            _upsert_downloaded_attachment(
                task_id,
                content_id,
                name=detail_file.name,
                file_path=_relative_to_root(self.download_root, detail_file),
                file_type="json",
            )
            if content:
                _upsert_downloaded_attachment(
                    task_id,
                    content_id,
                    name=md_file.name,
                    file_path=_relative_to_root(self.download_root, md_file),
                    file_type="md",
                )

        if detail_data is None and not attachment_rows:
            return True

        downlink_list = []
        if detail_data is not None:
            downlink_list = detail_data.get("downlinkList", [])

        if downlink_list:
            for idx, attachment in enumerate(downlink_list):
                title = attachment.get("title", f"attachment_{idx}")
                url = attachment.get("url", "")
                if not url:
                    continue
                file_ext = os.path.splitext(url.split("?")[0])[1] or ".bin"
                file_name = f"{title}{file_ext}" if not os.path.splitext(title)[1] else title
                file_path = folder_path / file_name
                _upsert_attachment(task_id, content_id, title, url, str(file_path))
                _upsert_downloaded_attachment(
                    task_id,
                    content_id,
                    name=file_name,
                    file_path=_relative_to_root(self.download_root, file_path),
                    file_type=_file_type(file_name),
                )

        attachment_rows = _list_attachments(task_id, content_id)
        all_done = True
        for attachment in attachment_rows:
            if stop_checker and stop_checker():
                return False
            if attachment["downloaded"]:
                continue
            success = session.download_file(attachment["url"], attachment["file_path"])
            if success:
                _mark_attachment_done(attachment["id"])
            else:
                all_done = False

        if _list_attachments(task_id, content_id):
            remaining = [a for a in _list_attachments(task_id, content_id) if not a["downloaded"]]
            if remaining:
                all_done = False

        return all_done

    def crawl(
        self,
        session: QianlimaSession,
        task_id: int,
        run_id: int,
        keywords: Iterable[str],
        area_ids: str = "",
        time_option: int = 4,
        search_type: int = 1,
        filter_condition: int = 1,
        info_type: str = "",
        notice_segment_type: str = "",
        page_size: int = 30,
        max_downloads: Optional[int] = None,
    ) -> Dict[str, int]:
        def stop_checker() -> bool:
            return _is_stop_requested(run_id)

        total_new = 0
        total_downloaded = 0
        for keyword in keywords:
            if stop_checker():
                return {
                    "new_count": total_new,
                    "downloaded_count": total_downloaded,
                    "pending_count": 0,
                    "status": "stopped",
                    "message": "stop requested",
                }
            self.logger.info("Start crawl keyword: %s", keyword)
            new_results = self._stage_search(
                session,
                task_id,
                keyword,
                page_size=page_size,
                area_ids=area_ids,
                time_option=time_option,
                search_type=search_type,
                filter_condition=filter_condition,
                info_type=info_type,
                notice_segment_type=notice_segment_type,
                stop_checker=stop_checker,
            )
            if stop_checker():
                return {
                    "new_count": total_new + len(new_results),
                    "downloaded_count": total_downloaded,
                    "pending_count": 0,
                    "status": "stopped",
                    "message": "stop requested",
                }
            total_new += len(new_results)
            queue_items = self._stage_persist_and_queue(task_id, keyword, new_results)
            if not queue_items:
                continue

            downloaded_count, remaining_count = self._stage_download_queue(
                session=session,
                task_id=task_id,
                run_id=run_id,
                keyword=keyword,
                queue_items=queue_items,
                max_downloads=max_downloads,
                total_downloaded=total_downloaded,
                stop_checker=stop_checker,
            )
            if stop_checker():
                return {
                    "new_count": total_new,
                    "downloaded_count": total_downloaded + downloaded_count,
                    "pending_count": remaining_count,
                    "status": "stopped",
                    "message": "stop requested",
                }
            total_downloaded += downloaded_count

        return {
            "new_count": total_new,
            "downloaded_count": total_downloaded,
            "pending_count": 0,
            "status": "success",
            "message": "ok",
        }

    def _stage_search(
        self,
        session: QianlimaSession,
        task_id: int,
        keyword: str,
        page_size: int,
        area_ids: str,
        time_option: int,
        search_type: int,
        filter_condition: int,
        info_type: str,
        notice_segment_type: str,
        stop_checker,
    ) -> List[Dict[str, Any]]:
        return self.search_with_incremental(
            session,
            task_id,
            keyword,
            page_size=page_size,
            area_ids=area_ids,
            time_option=time_option,
            search_type=search_type,
            filter_condition=filter_condition,
            info_type=info_type,
            notice_segment_type=notice_segment_type,
            stop_checker=stop_checker,
        )

    def _stage_persist_and_queue(
        self, task_id: int, keyword: str, new_results: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        with get_db() as conn:
            search_repo.upsert_many(conn, task_id, keyword, new_results, commit=False)
            pending = search_repo.list_pending(conn, task_id, keyword)
            download_queue_repo.enqueue_many(conn, task_id, keyword, pending, commit=False)
            queue_items = download_queue_repo.list_pending(conn, task_id, keyword)
            conn.commit()
        return queue_items

    def _stage_download_queue(
        self,
        session: QianlimaSession,
        task_id: int,
        run_id: int,
        keyword: str,
        queue_items: List[Dict[str, Any]],
        max_downloads: Optional[int],
        total_downloaded: int,
        stop_checker,
    ) -> tuple[int, int]:
        downloaded_count = 0
        done_ids: list[str] = []
        for row in queue_items:
            if max_downloads is not None and total_downloaded + downloaded_count >= max_downloads:
                break
            if stop_checker():
                break
            content_id = str(row["content_id"])
            area_id = str(row.get("area_id") or "")
            success = self.download_detail(
                session,
                task_id=task_id,
                run_id=run_id,
                content_id=content_id,
                area_id=area_id,
                stop_checker=stop_checker,
            )
            if success:
                downloaded_count += 1
                done_ids.append(content_id)

        with get_db() as conn:
            download_queue_repo.mark_done_many(conn, task_id, done_ids, commit=False)
            search_repo.mark_downloaded_many(conn, task_id, done_ids, downloaded=True, commit=False)
            remaining_count = len(download_queue_repo.list_pending(conn, task_id, keyword))
            conn.commit()
        return downloaded_count, remaining_count


def _is_stop_requested(run_id: int) -> bool:
    with get_db() as conn:
        return run_repo.get_stop_requested(conn, run_id)


def _get_detail_state(task_id: int, content_id: str) -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        return crawl_state_repo.get_detail_state(conn, task_id, content_id)


def _upsert_detail_state(
    task_id: int,
    content_id: str,
    area_id: str,
    folder_name: str,
    detail_done: int,
    md_done: int,
) -> None:
    with get_db() as conn:
        crawl_state_repo.upsert_detail_state(
            conn,
            task_id=task_id,
            content_id=content_id,
            area_id=area_id,
            folder_name=folder_name,
            detail_done=detail_done,
            md_done=md_done,
        )


def _upsert_attachment(task_id: int, content_id: str, title: str, url: str, file_path: str) -> None:
    with get_db() as conn:
        crawl_state_repo.upsert_attachment(conn, task_id, content_id, title, url, file_path)


def _list_attachments(task_id: int, content_id: str) -> List[Dict[str, Any]]:
    with get_db() as conn:
        return crawl_state_repo.list_attachments(conn, task_id, content_id)


def _mark_attachment_done(attachment_id: int) -> None:
    with get_db() as conn:
        crawl_state_repo.mark_attachment_done(conn, attachment_id)


def _upsert_search_results(task_id: int, keyword: str, results: List[Dict[str, Any]]) -> None:
    with get_db() as conn:
        search_repo.upsert_many(conn, task_id, keyword, results)


def _mark_search_result_downloaded(task_id: int, content_id: str, downloaded: bool) -> None:
    with get_db() as conn:
        search_repo.mark_downloaded(conn, task_id, content_id, downloaded)


def _list_pending_results(task_id: int, keyword: str) -> List[Dict[str, Any]]:
    with get_db() as conn:
        return search_repo.list_pending(conn, task_id, keyword)


def _enqueue_pending_results(task_id: int, keyword: str) -> None:
    pending = _list_pending_results(task_id, keyword)
    with get_db() as conn:
        download_queue_repo.enqueue_many(conn, task_id, keyword, pending)


def _list_download_queue(task_id: int, keyword: str) -> List[Dict[str, Any]]:
    with get_db() as conn:
        return download_queue_repo.list_pending(conn, task_id, keyword)


def _mark_download_queue_done(task_id: int, content_id: str) -> None:
    with get_db() as conn:
        download_queue_repo.mark_done(conn, task_id, content_id)


def _upsert_downloaded_item(task_id: int, content_id: str, detail_data: Dict[str, Any], folder_name: str) -> None:
    with get_db() as conn:
        crawl_state_repo.upsert_downloaded_item(conn, task_id, content_id, detail_data, folder_name)


def _upsert_downloaded_attachment(
    task_id: int,
    content_id: str,
    name: str,
    file_path: str,
    file_type: str,
) -> None:
    with get_db() as conn:
        crawl_state_repo.upsert_downloaded_attachment(conn, task_id, content_id, name, file_path, file_type)


def _file_type(name: str) -> str:
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    return ext or "file"


def _relative_to_root(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")
