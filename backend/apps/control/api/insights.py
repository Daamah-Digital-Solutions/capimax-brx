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
                         "kpis": [kpis.shown(k, texts) for texts in [kpis.edited_texts()] for k in kpis.KPIS]})


class KpiComputeView(_Numbers):
    def post(self, request):
        p = body(request)
        period, compare = _period(p)
        codes = p.get("codes") or [k.code for k in kpis.KPIS]
        unknown = [c for c in codes if c not in kpis.BY_CODE]
        if unknown:
            bad(f"Unknown KPI: {', '.join(unknown)}", "codes")
        with kpis.scoped(p.get("scope")):
            return Response([kpis.compute(kpis.BY_CODE[c], self.grant, period, compare) for c in codes])


class KpiDetailView(_Numbers):
    def post(self, request, code):
        k = kpis.BY_CODE.get(code)
        if k is None:
            raise NotFound("Unknown KPI.")
        p = body(request)
        period, compare = _period(p)
        with kpis.scoped(p.get("scope")):
            return Response({"definition": kpis.shown(k),
                             "value": kpis.compute(k, self.grant, period, compare or "previous")})


class DashboardView(_Numbers):
    def post(self, request, screen):
        if screen not in dashboard.SCREENS:
            raise NotFound("Unknown screen.")
        p = body(request)
        period, compare = _period(p)
        return Response(dashboard.build(screen, self.grant, period, compare, scope=p.get("scope")))


class DashboardExportView(_Numbers):
    """M01-D: the screen as a PDF / Excel / CSV file, built as a background job (audited)."""

    def post(self, request, screen):
        from ..exports import ExportError, export_grant
        from ..jobs import enqueue
        from .core import job_json

        if screen not in dashboard.SCREENS:
            raise NotFound("Unknown screen.")
        try:
            export_grant(self.grant)
        except ExportError as e:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(str(e))
        p = body(request)
        fmt = str(p.get("file_format") or p.get("format") or "pdf").lower()
        if fmt not in ("pdf", "xlsx", "csv"):
            bad("Unknown file format.", "file_format")
        period, compare = _period(p)
        lang = "ar" if str(p.get("lang") or self.lang()).startswith("ar") else "en"
        _code, en, ar, _k = dashboard.SCREENS[screen]
        # M01-C3: the file compares with what the screen compared with — previous, another period, or none
        from .. import dashboard_file

        try:
            compare = dashboard_file.clean_compare(compare)
        except (ValueError, TypeError):
            bad("Invalid comparison (\"previous\", \"none\" or a period with YYYY-MM-DD dates).", "compare")
        job = enqueue("export", user=request.user, title=ar if lang == "ar" else en,
                      params={"dashboard": screen, "format": fmt, "lang": lang, "period": period, "compare": compare,
                              "scope": kpis.clean_scope(p.get("scope")), "title": ar if lang == "ar" else en})
        return Response(job_json(job), status=201)


class DashboardScreensView(_Numbers):
    def get(self, request):
        return Response([{"key": k, "code": c, "en": en, "ar": ar, "kpis": codes}
                         for k, (c, en, ar, codes) in dashboard.SCREENS.items()])
