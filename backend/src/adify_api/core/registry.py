"""Import every ORM model module so SQLAlchemy can resolve all foreign keys.

The API imports the routers, which import the models as a side effect. A CLI process such
as ``python -m adify_api.jobs`` imports only a few modules, so a foreign key to a table in
another module (``orders.chat_id`` → ``chats``) would otherwise fail mapper configuration.
"""

from adify_api.accounts import models as _accounts  # noqa: F401
from adify_api.audit import models as _audit  # noqa: F401
from adify_api.auth import models as _auth  # noqa: F401
from adify_api.categories import models as _categories  # noqa: F401
from adify_api.chats import messages as _chat_messages  # noqa: F401
from adify_api.chats import models as _chats  # noqa: F401
from adify_api.listings import models as _listings  # noqa: F401
from adify_api.moderation import models as _moderation  # noqa: F401
from adify_api.notifications import models as _notifications  # noqa: F401
from adify_api.orders import dispute_models as _disputes  # noqa: F401
from adify_api.orders import models as _orders  # noqa: F401
from adify_api.orders import publication_models as _publications  # noqa: F401
from adify_api.payments import models as _payments  # noqa: F401
from adify_api.platform_settings import models as _platform_settings  # noqa: F401
from adify_api.reviews import models as _reviews  # noqa: F401
from adify_api.validation_rules import models as _validation_rules  # noqa: F401
from adify_api.verification import models as _verification  # noqa: F401
