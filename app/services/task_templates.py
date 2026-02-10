from __future__ import annotations

TASK_TEMPLATES = {
    "construction_cn": {
        "name": "工程招标-全国",
        "keyword": "工程,施工,建设",
        "filter_condition": 1,
        "area_ids": "2703",
        "time_option": 4,
        "search_type": 1,
        "info_type": "",
        "notice_segment_type": "",
        "page_size": 30,
        "download_dir": "",
        "enabled": True,
    },
    "it_procurement": {
        "name": "信息化采购",
        "keyword": "软件,系统,信息化,平台",
        "filter_condition": 1,
        "area_ids": "2703",
        "time_option": 4,
        "search_type": 1,
        "info_type": "",
        "notice_segment_type": "",
        "page_size": 30,
        "download_dir": "",
        "enabled": True,
    },
}


def list_templates() -> list[dict]:
    out = []
    for template_id, payload in TASK_TEMPLATES.items():
        item = dict(payload)
        item["template_id"] = template_id
        out.append(item)
    return out


def get_template(template_id: str) -> dict | None:
    payload = TASK_TEMPLATES.get(template_id)
    if not payload:
        return None
    return dict(payload)
