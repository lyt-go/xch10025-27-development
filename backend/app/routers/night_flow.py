"""同夜续办接口：分析详情、补证待办和照片核查。

这些是跨记录读取，不改变状态；所有状态流转仍在 app/services 里。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services import night_analysis as night
from app.services import service_for

router = APIRouter(prefix="/api", tags=["同夜续办"])


def _analysis_service():
    service = service_for(night.ANALYSIS_MODULE)
    assert service is not None
    return service


@router.get("/data_analysis/{entry_id}/night-detail")
def analysis_night_detail(entry_id: int) -> dict[str, Any]:
    """重新进入当夜分析详情页：列出材料、可用范围、比较草稿与发布门槛。"""
    service = _analysis_service()
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"分析记录 {entry_id} 不存在或已归档")
    return night.build_detail(entry)


@router.get("/behavior_observe/supplement-workbench")
def supplement_workbench() -> dict[str, Any]:
    """观测组的补证待办：退回观测与专项补查。"""
    service = service_for(night.OBS_MODULE)
    assert service is not None
    return service.supplement_workbench()


@router.get("/photo_archive/night-check")
def photo_night_check(night_key: str = Query(alias="night")) -> dict[str, Any]:
    """按同夜归属查照片核查状态。"""
    service = service_for(night.PHOTO_MODULE)
    assert service is not None
    photos = night.photos_for(night_key)
    return {
        "night": night_key,
        "items": photos,
        "verified": night.verified_photos_for(night_key),
    }
