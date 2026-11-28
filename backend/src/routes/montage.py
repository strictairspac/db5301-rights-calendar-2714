from fastapi import APIRouter, Depends, Header

from src.schemas.montage import ApprovalForm, CutForm, MontageForm, ReleaseForm, RightsForm
from src.services import montage
from src.services import montage_store
from src.services.security import current_user, operator, reviewer

router = APIRouter(prefix='/montages', tags=['montages'])


@router.get('')
def list_montages(_=Depends(current_user)):
    return montage_store.list_programmes()


@router.get('/releases')
def list_releases(_=Depends(current_user)):
    return montage_store.list_releases()


@router.get('/releases/{release_id}')
def get_release(release_id: int, _=Depends(current_user)):
    return montage_store.get_release(release_id)


@router.get('/spec')
def spec(_=Depends(current_user)):
    return montage_store.spec()


@router.post('', status_code=201)
def create_montage(form: MontageForm, actor=Depends(operator)):
    return montage_store.create_programme(form.payload, actor)


@router.get('/cuts/{cut_id}')
def get_cut(cut_id: int, _=Depends(current_user)):
    return montage_store.get_cut(cut_id)


@router.get('/{programme_id}')
def get_montage(programme_id: int, _=Depends(current_user)):
    return montage_store.get_programme(programme_id)


@router.post('/{programme_id}/cuts', status_code=201)
def add_cut(programme_id: int, form: CutForm, actor=Depends(operator)):
    return montage_store.add_cut(programme_id, form.segments, actor)


@router.post('/{programme_id}/rights', status_code=201)
def add_rights(programme_id: int, form: RightsForm, actor=Depends(operator)):
    return montage_store.add_rights(programme_id, form.rights, actor)


@router.post('/cuts/{cut_id}/approval')
def approve_cut(cut_id: int, form: ApprovalForm, actor=Depends(reviewer)):
    return montage_store.approve_cut(cut_id, form.note, actor)


@router.post('/cuts/{cut_id}/release', status_code=201)
def release_cut(cut_id: int, form: ReleaseForm, actor=Depends(operator),
                idempotency_key: str | None = Header(default=None, alias='Idempotency-Key')):
    return montage_store.release_cut(cut_id, form.idempotency_key or idempotency_key, actor)
