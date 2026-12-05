from apps.engineering.selectors import revisions_for

from .models import Comment, CommentSheet


def sheets_for(user, project):
    revs = revisions_for(user, project).values("id")
    return (CommentSheet.objects.filter(project=project, document_revision_id__in=revs)
            .select_related("document_revision__document", "reviewer_company", "transmittal", "created_by"))


def comments_for(user, project):
    return (Comment.objects.filter(sheet__in=sheets_for(user, project).values("id"))
            .select_related("sheet__document_revision__document__discipline", "sheet__reviewer_company", "discipline", "responded_by",
                            "resolved_by", "created_by", "carried_from__sheet"))
