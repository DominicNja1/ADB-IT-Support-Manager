"""Top-level URL routes for the Django project."""

from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.views.static import serve
from itsupportapp.views import (
    api_issues,
    api_session,
    create_issue,
    export_machine_issues_csv,
    home,
    officer_login,
    officer_logout,
    update_issue_status,
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', home, name='home'),
    path('api/session/', api_session, name='api-session'),
    path('api/login/', officer_login, name='api-login'),
    path('api/logout/', officer_logout, name='api-logout'),
    path('api/issues/', api_issues, name='api-issues'),
    path(
        'api/issues/export/csv/',
        export_machine_issues_csv,
        name='api-export-machine-issues-csv',
    ),
    path('api/issues/create/', create_issue, name='api-create-issue'),
    path(
        'api/issues/<str:issue_id>/status/',
        update_issue_status,
        name='api-update-issue-status',
    ),
    path(
        'static/<path:path>',
        serve,
        {'document_root': settings.STATICFILES_DIRS[0]},
    ),
]
