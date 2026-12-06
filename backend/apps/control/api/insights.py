"""KPIs (36, with definitions and drill-downs) and the 8 executive dashboard screens (M01)."""
from __future__ import annotations

from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .. import dashboard, kpis
from ..models import Access
from .common import ControlView, bad, body


class _Numbers(ControlView):
    # Numbers & reports: the dashboards need at least masked (aggregated) access to figures.
    required = ("numbers", Access.MASKED)


def _period(p):
    try:
        return kpis.resolve_period(p.get("period")), p.get("compare")
    except (ValueError, TypeError):
        bad("Invalid period (use YYYY-MM-DD).", "period")


class KpiListView(_Numbers):
    def get(self, request):
        return Response({"groups": [{"key": k, "en": en, "ar": ar} for k, (en, ar) in kpis.GROUPS.items()],
                         "kpis": [kpis.definition(k) for k in kpis.KPIS]})


class KpiComputeView(_Numbers):
    def post(self, request):
        p = body(request)
        period, compare = _period(p)
        codes = p.get("codes") or [k.code for k in kpis.KPIS]
        unknown = [c for c in codes if c not in kpis.BY_CODE]
        if unknown:
            bad(f"Unknown KPI: {', '.join(unknown)}", "codes")
        return Response([kpis.compute(kpis.BY_CODE[c], self.grant, period, compare) for c in codes])


class KpiDetailView(_Numbers):
    def post(self, request, code):
        k = kpis.BY_CODE.get(code)
        if k is None:
            raise NotFound("Unknown KPI.")
        period, compare = _period(body(request))
        return Response({"definition": kpis.definition(k),
                         "value": kpis.compute(k, self.grant, period, compare or "previous")})


class DashboardView(_Numbers):
    def post(self, request, screen):
        if screen not in dashboard.SCREENS:
            raise NotFound("Unknown screen.")
        period, compare = _period(body(request))
        return Response(dashboard.build(screen, self.grant, period, compare))


class DashboardScreensView(_Numbers):
    def get(self, request):
        return Response([{"key": k, "code": c, "en": en, "ar": ar, "kpis": codes}
                         for k, (c, en, ar, codes) in dashboard.SCREENS.items()])
