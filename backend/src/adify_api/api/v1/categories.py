from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.categories import service
from adify_api.categories.models import AdCategory
from adify_api.categories.schemas import (
    AdminCategoryResponse,
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
)
from adify_api.categories.service import CategoryError
from adify_api.core.db import get_session

router = APIRouter(tags=["Categories"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SlugPath = Annotated[str, Path(max_length=40)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
}
ONE_CATEGORY_ERRORS = ERRORS | {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such category"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The name is taken, the category is in use, or it is the last active one",
    },
}


def _http_error(error: CategoryError) -> HTTPException:
    loc = ["body", error.field] if error.field else ["body"]
    return HTTPException(
        status_code=error.status_code,
        detail=[{"loc": loc, "msg": error.msg, "type": error.type}],
    )


async def _admin_view(session: AsyncSession, category: AdCategory) -> AdminCategoryResponse:
    used = (await service.usage(session)).get(category.slug, service.Usage())
    return AdminCategoryResponse.from_model(
        category, active_listings=used.active_listings, listings=used.listings
    )


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(session: SessionDep) -> list[CategoryResponse]:
    """FR-014: every ad category in display order, with its current name and placement
    preset. Offer only ``active`` ones for new listings; show any category's name for the
    listings that keep it. No sign-in needed."""
    return [CategoryResponse.from_model(item) for item in await service.all_categories(session)]


@router.get("/admin/categories", response_model=list[AdminCategoryResponse], responses=ERRORS)
async def admin_categories(
    account: AdministratorAccount, session: SessionDep
) -> list[AdminCategoryResponse]:
    """FR-114: every category with the number of listings that use it."""
    used = await service.usage(session)
    return [
        AdminCategoryResponse.from_model(
            item,
            active_listings=used.get(item.slug, service.Usage()).active_listings,
            listings=used.get(item.slug, service.Usage()).listings,
        )
        for item in await service.all_categories(session)
    ]


@router.post(
    "/admin/categories",
    status_code=status.HTTP_201_CREATED,
    response_model=AdminCategoryResponse,
    responses=ERRORS
    | {status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Name or slug taken"}},
)
async def create_category(
    data: CategoryCreate, account: AdministratorAccount, session: SessionDep
) -> AdminCategoryResponse:
    """FR-114: add an active category at the end of the list. The slug comes from the name
    unless sent and never changes; audited as ``category.created``."""
    try:
        category = await service.create_category(session, account, data)
    except CategoryError as error:
        raise _http_error(error) from None
    return await _admin_view(session, category)


@router.patch(
    "/admin/categories/{slug}", response_model=AdminCategoryResponse, responses=ONE_CATEGORY_ERRORS
)
async def update_category(
    slug: SlugPath, data: CategoryUpdate, account: AdministratorAccount, session: SessionDep
) -> AdminCategoryResponse:
    """FR-114, FR-115: rename, activate or deactivate, or replace the placement preset.

    - A new name shows everywhere at once; listings keep the slug.
    - A deactivated category is not offered for new listings; listings that use it keep
      it. The last active category cannot be deactivated (`409 last_active_category`).
    - A new preset applies to listings published from now on. Existing listings and orders
      keep the preset they were created with.

    Each change is audited with its old and new value (FR-116). A failed rule saves nothing.
    """
    try:
        category = await service.get_category(session, slug)
        category = await service.update_category(session, account, category, data)
    except CategoryError as error:
        raise _http_error(error) from None
    return await _admin_view(session, category)


@router.delete(
    "/admin/categories/{slug}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ONE_CATEGORY_ERRORS,
)
async def delete_category(
    slug: SlugPath, account: AdministratorAccount, session: SessionDep
) -> Response:
    """FR-114: delete a category no listing uses. A category used by any listing, whatever
    its state, can only be deactivated (`409 category_in_use`); audited as
    ``category.deleted``."""
    try:
        category = await service.get_category(session, slug)
        await service.delete_category(session, account, category)
    except CategoryError as error:
        raise _http_error(error) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
