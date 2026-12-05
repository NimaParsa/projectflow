from django.urls import path

from .views import CommentSheetViewSet as S, CommentViewSet as C

P = "projects/<uuid:project_id>/"

urlpatterns = [
    path(f"{P}comment-sheets/", S.as_view({"get": "list", "post": "create"}), name="comment-sheet-list"),
    path(f"{P}comment-sheets/<uuid:pk>/", S.as_view({"get": "retrieve", "patch": "partial_update"}), name="comment-sheet-detail"),
    path(f"{P}comment-sheets/<uuid:pk>/comments/", S.as_view({"post": "add_comment"}), name="comment-sheet-comments"),
    path(f"{P}comment-sheets/<uuid:pk>/close/", S.as_view({"post": "close"}), name="comment-sheet-close"),
    path(f"{P}comment-sheets/<uuid:pk>/reopen/", S.as_view({"post": "reopen"}), name="comment-sheet-reopen"),
    path(f"{P}comment-sheets/<uuid:pk>/carry-forward/", S.as_view({"post": "carry_forward"}), name="comment-sheet-carry"),
    path(f"{P}comment-sheets/<uuid:pk>/export/", S.as_view({"get": "export"}), name="comment-sheet-export"),
    path(f"{P}comments/", C.as_view({"get": "list"}), name="comment-list"),
    path(f"{P}comments/export/", C.as_view({"get": "export"}), name="comment-export"),
    path(f"{P}comments/<uuid:pk>/", C.as_view({"get": "retrieve", "patch": "partial_update"}), name="comment-detail"),
    path(f"{P}comments/<uuid:pk>/history/", C.as_view({"get": "history"}), name="comment-history"),
    *[path(f"{P}comments/<uuid:pk>/{a}/", C.as_view({"post": a}), name=f"comment-{a}") for a in ("respond", "resolve", "reject", "close", "reopen")],
]
