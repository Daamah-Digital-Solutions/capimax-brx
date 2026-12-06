from decimal import Decimal

from apps.control.models import StaffRole, StaffRoleAssignment
from apps.core.models import User
from apps.properties.models import Property
from apps.properties.tests import _valid_property_kwargs
from apps.wallets.models import OwnershipToken, UserBalance
from apps.wallets.services import get_or_create_custodial_wallet


def staff(email, role_code=None, *, superuser=False):
    if superuser:
        return User.objects.create_superuser(email=email, password="pw-12345-strong")
    u = User.objects.create_user(email=email, password="pw-12345-strong", is_staff=True)
    if role_code:
        StaffRoleAssignment.objects.create(user=u, role=StaffRole.objects.get(code=role_code))
    return u


def investor(email):
    return User.objects.create_user(email=email, password="pw-12345-strong")


def prop(slug="ccprop", **kw):
    p = Property(**_valid_property_kwargs(slug=slug, name=f"Prop {slug}", **kw))
    p.save()
    return p


def holder(email, p, amount):
    user = investor(email)
    wallet, _ = get_or_create_custodial_wallet(user)
    OwnershipToken.objects.create(
        wallet=wallet, property_id=p.slug, property_name=p.name, token_symbol="BRX1",
        token_amount=amount, token_value_usd=Decimal(amount) * 100,
        status=OwnershipToken.Status.ACTIVE,
    )
    return user


def balance(user):
    b = UserBalance.objects.filter(user=user).first()
    return b.current_balance if b else Decimal("0")
