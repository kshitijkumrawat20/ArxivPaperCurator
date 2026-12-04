from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError

from src.dependencies import SessionDep, UserProfileDep
from src.models.saved_paper import SavedPaper
from src.models.saved_project import SavedProject
from src.schema.api.user import (
    SavedPaperCreate,
    SavedPaperResponse,
    SavedProjectCreate,
    SavedProjectResponse,
    UserProfileResponse,
)


router = APIRouter(prefix="/api/v1/me", tags=["user workspace"])


@router.get("", response_model=UserProfileResponse)
def get_my_profile(profile: UserProfileDep, db: SessionDep) -> UserProfileResponse:
    saved_papers_count = (
        db.query(SavedPaper).filter(SavedPaper.user_id == profile.user_id).count()
    )
    saved_projects_count = (
        db.query(SavedProject).filter(SavedProject.user_id == profile.user_id).count()
    )
    return UserProfileResponse(
        user_id=profile.user_id,
        email=profile.email,
        daily_credits_remaining=profile.daily_credits_remaining,
        credits_reset_at=profile.credits_reset_at,
        saved_papers_count=saved_papers_count,
        saved_projects_count=saved_projects_count,
    )


@router.get("/saved-papers", response_model=list[SavedPaperResponse])
def list_saved_papers(profile: UserProfileDep, db: SessionDep) -> list[SavedPaper]:
    return (
        db.query(SavedPaper)
        .filter(SavedPaper.user_id == profile.user_id)
        .order_by(SavedPaper.created_at.desc())
        .all()
    )


@router.post(
    "/saved-papers",
    response_model=SavedPaperResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_paper(
    payload: SavedPaperCreate,
    profile: UserProfileDep,
    db: SessionDep,
) -> SavedPaper:
    existing = (
        db.query(SavedPaper)
        .filter(
            SavedPaper.user_id == profile.user_id,
            SavedPaper.arxiv_id == payload.arxiv_id,
        )
        .one_or_none()
    )
    if existing is not None:
        if payload.notes is not None and payload.notes != existing.notes:
            existing.notes = payload.notes
            db.commit()
        return existing

    saved_paper = SavedPaper(
        user_id=profile.user_id,
        arxiv_id=payload.arxiv_id,
        notes=payload.notes,
    )
    db.add(saved_paper)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(SavedPaper)
            .filter(
                SavedPaper.user_id == profile.user_id,
                SavedPaper.arxiv_id == payload.arxiv_id,
            )
            .one_or_none()
        )
        if existing is None:
            raise
        return existing
    db.refresh(saved_paper)
    return saved_paper


@router.delete("/saved-papers/{arxiv_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_paper(arxiv_id: str, profile: UserProfileDep, db: SessionDep) -> Response:
    saved_paper = (
        db.query(SavedPaper)
        .filter(
            SavedPaper.user_id == profile.user_id,
            SavedPaper.arxiv_id == arxiv_id,
        )
        .one_or_none()
    )
    if saved_paper is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved paper not found")
    db.delete(saved_paper)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects", response_model=list[SavedProjectResponse])
def list_saved_projects(profile: UserProfileDep, db: SessionDep) -> list[SavedProject]:
    return (
        db.query(SavedProject)
        .filter(SavedProject.user_id == profile.user_id)
        .order_by(SavedProject.created_at.desc())
        .all()
    )


@router.post(
    "/projects",
    response_model=SavedProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_project(
    payload: SavedProjectCreate,
    profile: UserProfileDep,
    db: SessionDep,
) -> SavedProject:
    project = SavedProject(
        user_id=profile.user_id,
        name=payload.name,
        description=payload.description,
        tech_stack=payload.tech_stack,
        constraints=payload.constraints,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_saved_project(
    project_id: UUID,
    profile: UserProfileDep,
    db: SessionDep,
) -> Response:
    project = (
        db.query(SavedProject)
        .filter(
            SavedProject.user_id == profile.user_id,
            SavedProject.id == project_id,
        )
        .one_or_none()
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved project not found")
    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
