from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/"
T = v.TransmittalViewSet


def act(name, method="post"):
    return T.as_view({method: name})


urlpatterns = [
    path(f"{P}transmittals/", T.as_view({"get": "list", "post": "create"}), name="transmittal-list"),
    path(f"{P}transmittals/export/", act("export", "get"), name="transmittal-export"),
    path(f"{P}transmittals/next-number/", v.NextNumberView.as_view(), name="transmittal-next-number"),
    path(f"{P}transmittals/suggest-recipients/", v.SuggestRecipientsView.as_view(), name="transmittal-suggest"),
    path(f"{P}transmittals/settings/", v.TransmittalSettingsView.as_view(), name="transmittal-settings"),
    path(f"{P}transmittals/<uuid:pk>/", T.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}), name="transmittal-detail"),
    path(f"{P}transmittals/<uuid:pk>/items/", act("add_items"), name="transmittal-items"),
    path(f"{P}transmittals/<uuid:pk>/items/<uuid:item_id>/", T.as_view({"patch": "update_item", "delete": "remove_item"}), name="transmittal-item"),
    path(f"{P}transmittals/<uuid:pk>/items/<uuid:item_id>/response/", act("respond_item"), name="transmittal-item-response"),
    path(f"{P}transmittals/<uuid:pk>/copies/", T.as_view({"put": "set_copies"}), name="transmittal-copies"),
    *[path(f"{P}transmittals/<uuid:pk>/{a.replace('_', '-')}/", act(a), name=f"transmittal-{a}")
      for a in ("ready", "to_draft", "send", "register", "acknowledge", "close", "cancel")],
    path(f"{P}transmittals/<uuid:pk>/pdf/", act("pdf", "get"), name="transmittal-pdf"),
    path(f"{P}transmittals/<uuid:pk>/files/", act("files", "get"), name="transmittal-files"),
    path(f"{P}transmittal-purposes/", v.PurposeViewSet.as_view({"get": "list", "post": "create"}), name="purpose-list"),
    path(f"{P}transmittal-purposes/<uuid:pk>/", v.PurposeViewSet.as_view({"patch": "partial_update"}), name="purpose-detail"),
    path(f"{P}distribution-rules/", v.DistributionRuleViewSet.as_view({"get": "list", "post": "create"}), name="distribution-list"),
    path(f"{P}distribution-rules/<uuid:pk>/", v.DistributionRuleViewSet.as_view({"patch": "partial_update", "delete": "destroy"}), name="distribution-detail"),
    path(f"{P}branding/", v.BrandingViewSet.as_view({"get": "list", "post": "create"}), name="branding-list"),
    path(f"{P}branding/<uuid:pk>/", v.BrandingViewSet.as_view({"delete": "destroy"}), name="branding-detail"),
    path(f"{P}branding/<uuid:pk>/image/", v.BrandingViewSet.as_view({"get": "image"}), name="branding-image"),
]
