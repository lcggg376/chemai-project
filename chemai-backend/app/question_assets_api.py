"""Authenticated reading of independent question illustrations."""
from typing import Annotated
from fastapi import APIRouter, Depends, Path, Query, HTTPException
from fastapi.responses import FileResponse
from .api import DB
from .auth import Principal, current_user
from .services.question_visuals import authorize
from .services.ocr_media import private_path

router = APIRouter(prefix='/api/question-assets', tags=['试题插图'])


@router.get('/{asset_id}')
def image(asset_id: Annotated[str, Path(pattern=r'^[a-f0-9]{32}$')], db: DB,
          user: Annotated[Principal, Depends(current_user)],
          diagnosis_record_id: Annotated[int | None, Query(gt=0, le=2**63-1)] = None):
    asset = authorize(db, user, asset_id, diagnosis_record_id)
    path = private_path(asset.storage_key)
    if not path.is_file():
        raise HTTPException(404, '插图文件暂不可用，请联系教师恢复后重新打开题目')
    return FileResponse(path,
                        media_type='image/png' if asset.storage_key.endswith('.png') else 'image/jpeg',
                        headers={'Cache-Control': 'no-store'})
