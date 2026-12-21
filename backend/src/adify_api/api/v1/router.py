"""Version one of the shared REST contract."""

from fastapi import APIRouter

from adify_api.api.v1.accounts import router as accounts_router
from adify_api.api.v1.audit_log import router as audit_log_router
from adify_api.api.v1.auth import router as auth_router
from adify_api.api.v1.categories import router as categories_router
from adify_api.api.v1.chargebacks import router as chargebacks_router
from adify_api.api.v1.chats import router as chats_router
from adify_api.api.v1.disputes import router as disputes_router
from adify_api.api.v1.health import router as health_router
from adify_api.api.v1.listings import router as listings_router
from adify_api.api.v1.messages import router as messages_router
from adify_api.api.v1.moderation import router as moderation_router
from adify_api.api.v1.moderation_removals import router as moderation_removals_router
from adify_api.api.v1.moderation_reports import router as moderation_reports_router
from adify_api.api.v1.notifications import router as notifications_router
from adify_api.api.v1.orders import router as orders_router
from adify_api.api.v1.payments import router as payments_router
from adify_api.api.v1.platform_settings import router as platform_settings_router
from adify_api.api.v1.price_changes import router as price_changes_router
from adify_api.api.v1.publications import router as publications_router
from adify_api.api.v1.push_devices import router as push_devices_router
from adify_api.api.v1.reviews import router as reviews_router
from adify_api.api.v1.sanctions import router as sanctions_router
from adify_api.api.v1.social_accounts import router as social_accounts_router
from adify_api.api.v1.staff import router as staff_router
from adify_api.api.v1.validation_rules import router as validation_rules_router
from adify_api.api.v1.verification import router as verification_router
from adify_api.api.v1.websites import router as websites_router

router = APIRouter(prefix="/api/v1")
router.include_router(health_router)
router.include_router(accounts_router)
router.include_router(verification_router)
router.include_router(auth_router)
router.include_router(listings_router)
router.include_router(chats_router)
router.include_router(messages_router)
router.include_router(moderation_router)
router.include_router(moderation_removals_router)
router.include_router(moderation_reports_router)
router.include_router(orders_router)
router.include_router(disputes_router)
router.include_router(publications_router)
router.include_router(price_changes_router)
router.include_router(payments_router)
router.include_router(platform_settings_router)
router.include_router(categories_router)
router.include_router(validation_rules_router)
router.include_router(staff_router)
router.include_router(chargebacks_router)
router.include_router(reviews_router)
router.include_router(sanctions_router)
router.include_router(notifications_router)
router.include_router(push_devices_router)
router.include_router(audit_log_router)
router.include_router(social_accounts_router)
router.include_router(websites_router)
