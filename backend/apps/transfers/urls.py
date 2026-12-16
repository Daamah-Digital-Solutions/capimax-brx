"""Gift / family-transfer / inheritance routes — mounted at /api/transfers/."""
from django.urls import path

from . import views

app_name = "transfers"

urlpatterns = [
    path("", views.TransferListView.as_view(), name="list"),
    path("giftable/", views.GiftableView.as_view(), name="giftable"),
    path("gifts/", views.GiftCreateView.as_view(), name="gift-create"),
    path("family/", views.FamilyTransferCreateView.as_view(), name="family-create"),
    path("<uuid:pk>/cancel/", views.TransferCancelView.as_view(), name="cancel"),
    path("estate/beneficiaries/", views.BeneficiariesView.as_view(), name="beneficiaries"),
    path("estate/beneficiaries/<uuid:pk>/", views.BeneficiaryDetailView.as_view(), name="beneficiary"),
    path("estate/beneficiaries/<uuid:pk>/certificate/", views.BeneficiaryCertificateView.as_view(),
         name="beneficiary-certificate"),
    path("estate/beneficiaries/<uuid:pk>/documents/", views.BeneficiaryDocumentsView.as_view(),
         name="beneficiary-documents"),
    path("estate/beneficiaries/<uuid:pk>/documents/<uuid:doc>/", views.BeneficiaryDocumentView.as_view(),
         name="beneficiary-document"),
    path("estate/claims/", views.EstateClaimsView.as_view(), name="claims"),
]
