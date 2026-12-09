"""Shared pieces of the Control Center API (/api/control/)."""
from __future__ import annotations

from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from ..models import Access
from ..permissions import HasControlAccess, request_grant


class ControlView(APIView):
    """Every Control Center endpoint: signed in + a Control Center role. A view narrows it
    further with `required = (capability, minimum level)` (or a callable of the request)."""

    permission_classes = [IsAuthenticated, HasControlAccess]
    required = None

    @property
    def grant(self):
        return request_grant(self.request)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        from django.utils import translation

        from apps.control.datasets.base import LANG

        self._lang_token = LANG.set(self.lang())
        translation.activate(self.lang())  # Django / DRF validation messages in the reader's language

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if self.lang() == "ar" and getattr(response, "data", None) is not None:
            from apps.control.messages_ar import translate_data

            response.data = translate_data(response.data)
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        from django.utils import translation

        response = super().finalize_response(request, response, *args, **kwargs)
        translation.deactivate()
        token = getattr(self, "_lang_token", None)
        if token is not None:
            # the reader's language belongs to this request only (a thread serves the next one)
            from apps.control.datasets.base import LANG

            LANG.reset(token)
            self._lang_token = None
        return response

    def lang(self) -> str:
        v = (self.request.query_params.get("lang") or self.request.headers.get("X-Control-Lang") or "en").lower()
        return "ar" if v.startswith("ar") else "en"

    def need(self, capability: str, minimum: str = Access.VIEW, message: str = ""):
        if not self.grant.at_least(capability, minimum):
            raise PermissionDenied(message or f"Your role does not allow this ({capability}).")


def body(request) -> dict:
    data = request.data if isinstance(request.data, dict) else {}
    return data


def get_or_404(qs, **kw):
    obj = qs.filter(**kw).first()
    if obj is None:
        raise NotFound()
    return obj


def bad(message, field="detail"):
    raise ValidationError({field: message})
