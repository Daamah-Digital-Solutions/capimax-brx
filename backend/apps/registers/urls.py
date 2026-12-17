from django.urls import path

from . import api

urlpatterns = [
    path("meta/", api.MetaView.as_view()),
    path("options/", api.OptionListView.as_view()),
    path("options/<str:pk>/", api.OptionDetailView.as_view()),
    # 1 — providers, services, prices, fees
    path("providers/", api.ProviderListView.as_view()),
    path("providers/<str:pk>/", api.ProviderDetailView.as_view()),
    path("providers/<str:pk>/services/", api.ServiceCreateView.as_view()),
    path("services/<str:pk>/", api.ServiceDetailView.as_view()),
    path("services/<str:pk>/rates/", api.RateCreateView.as_view()),
    path("services/<str:pk>/usage/", api.UsageEstimateView.as_view()),
    path("rates/<str:pk>/", api.RateDetailView.as_view()),
    path("fees/", api.FeeListView.as_view()),
    path("fees/import/", api.FeeImportView.as_view()),
    path("fees/import/template/", api.FeeImportTemplateView.as_view()),
    path("fees/import/gateways/", api.FeeGatewayImportView.as_view()),
    path("fees/<str:pk>/", api.FeeDetailView.as_view()),
    path("fees/<str:pk>/book-expense/", api.FeeBookExpenseView.as_view()),
    # 2 — technical assets
    path("assets/", api.AssetListView.as_view()),
    path("assets/commitments/", api.CommitmentsView.as_view()),
    path("assets/<str:pk>/", api.AssetDetailView.as_view()),
    path("assets/<str:pk>/events/", api.AssetEventView.as_view()),
    # 3 — expenses
    path("expenses/", api.ExpenseListView.as_view()),
    path("expenses/<str:pk>/", api.ExpenseDetailView.as_view()),
    path("expenses/<str:pk>/payments/", api.ExpensePaymentView.as_view()),
    path("expenses/<str:pk>/payments/<str:pid>/reverse/", api.ExpensePaymentReverseView.as_view()),
    path("expenses/<str:pk>/<str:action>/", api.ExpenseActionView.as_view()),
    path("recurring/", api.RecurringListView.as_view()),
    path("recurring/run/", api.RecurringRunView.as_view()),
    path("recurring/<str:pk>/", api.RecurringDetailView.as_view()),
    path("approval-rules/", api.ApprovalRuleListView.as_view()),
    path("approval-rules/<str:pk>/", api.ApprovalRuleDetailView.as_view()),
    # 4 — rights
    path("rights/", api.RightListView.as_view()),
    path("rights/statement/", api.RightsStatementView.as_view()),
    path("rights/pack/", api.DocumentPackView.as_view()),
    path("rights/<str:pk>/", api.RightDetailView.as_view()),
    path("rights/<str:pk>/<str:action>/", api.RightActionView.as_view()),
    # documents
    path("documents/", api.DocumentListView.as_view()),
    path("documents/<str:pk>/", api.DocumentDetailView.as_view()),
    path("documents/<str:pk>/preview/", api.DocumentFileView.as_view(download=False)),
    path("documents/<str:pk>/download/", api.DocumentFileView.as_view(download=True)),
    path("documents/<str:pk>/<str:action>/", api.DocumentActionView.as_view()),
    # alerts, settings, permissions, operating result
    path("alerts/run/", api.AlertRunView.as_view()),
    path("alerts/<str:pk>/", api.AlertDetailView.as_view()),
    path("settings/", api.SettingsView.as_view()),
    path("permissions/", api.RegisterPermissionsView.as_view()),
    path("operating-result/", api.OperatingResultView.as_view()),
]
