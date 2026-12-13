"""HTTP views and JSON API endpoints for authentication and issue tracking."""

import uuid

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import (
    Branch,
    HardwareType,
    IssueOfficerActivity,
    Machine,
    MachineIssue,
)


def _serialize_issue(issue):
    """Convert an issue model instance into the browser API data shape."""

    return {
        'id': issue.issue_id,
        'timestamp': issue.recorded_at.strftime('%Y-%m-%d %H:%M:%S'),
        'recordedAt': issue.recorded_at.strftime('%Y-%m-%d %H:%M:%S'),
        'progressAt': issue.progress_at.strftime('%Y-%m-%d %H:%M:%S') if issue.progress_at else None,
        'dispatchAt': issue.dispatch_at.strftime('%Y-%m-%d %H:%M:%S') if issue.dispatch_at else None,
        'branch': issue.branch.branch_name,
        'region': issue.branch.region.region_name if issue.branch.region else '',
        'department': issue.department,
        'handledBy': issue.recorded_by_officer.name,
        'progressBy': (
            issue.progressed_by_officer.name
            if issue.progressed_by_officer
            else None
        ),
        'dispatchedBy': (
            issue.dispatched_by_officer.name
            if issue.dispatched_by_officer
            else None
        ),
        'workedBy': [
            activity.officer.name for activity in issue.officer_activities.all()
        ],
        'machineTag': issue.machine.machine_tag,
        'serialNumber': issue.machine.serial_number,
        'hardwareType': issue.machine.hardware_type.type_name,
        'issueStatus': issue.issue_status,
        'statusUpdatedAt': issue.status_updated_at.strftime('%Y-%m-%d %H:%M:%S'),
        'summary': issue.summary,
        'dispatchNote': issue.dispatch_note,
        'waybillNumber': issue.waybill_number,
        'jiraReference': issue.jira_reference,
    }


def _get_issues():
    """Load ordered issue records with their related data."""

    queryset = (
        MachineIssue.objects.select_related(
            'branch',
            'branch__region',
            'machine__hardware_type',
            'recorded_by_officer',
            'progressed_by_officer',
            'dispatched_by_officer',
        )
        .prefetch_related(
            Prefetch(
                'officer_activities',
                queryset=IssueOfficerActivity.objects.select_related('officer'),
            )
        )
        .order_by('-recorded_at')
    )
    return [_serialize_issue(issue) for issue in queryset]


def _get_branches():
    """Serialize branches for branch selectors and dashboard filters."""

    return [
        {
            'name': branch.branch_name,
            'region': branch.region.region_name if branch.region else '',
            'locationType': branch.location_type,
            'isHeadOffice': branch.is_head_office,
        }
        for branch in Branch.objects.select_related('region').order_by(
            'branch_name'
        )
    ]


def _officer_data(user):
    """Serialize the authenticated officer profile."""

    return {'name': user.name, 'email': user.email, 'role': user.role}


def _unauthorized():
    """Return the standard API response for unauthenticated requests."""

    return JsonResponse({'error': 'Sign in to continue.'}, status=401)


@ensure_csrf_cookie
def home(request):
    """Render the single-page application shell."""

    return render(request, 'index.html')


@require_GET
def api_session(request):
    """Return the authenticated officer profile and initial application data."""

    if not request.user.is_authenticated:
        return _unauthorized()
    return JsonResponse(
        {
            'officer': _officer_data(request.user),
            'issues': _get_issues(),
            'branches': _get_branches(),
        }
    )


@require_POST
def officer_login(request):
    """Authenticate an officer by email or full name."""

    identifier = request.POST.get('identifier', '').strip()
    password = request.POST.get('password', '')
    if not identifier or not password:
        return JsonResponse(
            {'error': 'Enter your email or full name and password.'},
            status=400,
        )

    user_model = get_user_model()
    officer = user_model.objects.filter(
        Q(email__iexact=identifier) | Q(name__iexact=identifier)
    ).first()
    user = (
        authenticate(request, username=officer.email, password=password)
        if officer
        else None
    )
    if user is None:
        return JsonResponse({'error': 'Invalid email/name or password.'}, status=401)

    login(request, user)
    return JsonResponse(
        {
            'officer': _officer_data(user),
            'issues': _get_issues(),
            'branches': _get_branches(),
            'csrfToken': get_token(request),
        }
    )


@require_POST
def officer_logout(request):
    """Log out the current officer."""

    logout(request)
    return JsonResponse({'ok': True})


@require_GET
def api_issues(request):
    """Return issue and branch data for refresh operations."""

    if not request.user.is_authenticated:
        return _unauthorized()
    return JsonResponse({
        'issues': _get_issues(),
        'branches': _get_branches(),
    })


@require_POST
def create_issue(request):
    """Validate and create a machine issue and its recorded-stage activity."""

    if not request.user.is_authenticated:
        return _unauthorized()

    required_fields = (
        'machine_tag',
        'branch',
        'serial_number',
        'hardware_type',
        'summary',
    )
    values = {field: request.POST.get(field, '').strip() for field in required_fields}
    if any(not value for value in values.values()):
        return JsonResponse(
            {'error': 'Complete all required machine issue fields.'},
            status=400,
        )

    department = request.POST.get('department', '').strip()
    jira_reference = request.POST.get('jira_reference', '').strip()
    is_head_office = values['branch'].casefold() in {
        'head office',
        'adb house branch',
        'adb house branch (head office)',
    }
    if is_head_office and not department:
        return JsonResponse(
            {'error': 'Department is required for Head Office issues.'},
            status=400,
        )

    legacy_branch_mappings = {
        'head office': 'Head Office',
        'accra main branch': 'Accra New Town',
        'kumasi adum branch': 'Kumasi Adum',
        'tema harbour branch': 'Tema Main',
        'takoradi market circle branch': 'Takoradi',
    }
    normalized_branch = legacy_branch_mappings.get(
        values['branch'].casefold(),
        values['branch'],
    )
    values['branch'] = normalized_branch

    try:
        with transaction.atomic():
            branch, _ = Branch.objects.get_or_create(
                branch_name=values['branch'],
                defaults={'is_head_office': is_head_office},
            )
            hardware_type, _ = HardwareType.objects.get_or_create(
                type_name=values['hardware_type']
            )
            machine = (
                Machine.objects.select_related('branch', 'hardware_type')
                .filter(
                    machine_tag=values['machine_tag'],
                    serial_number=values['serial_number'],
                    hardware_type=hardware_type,
                    branch=branch,
                    department=department,
                )
                .first()
            )
            if machine is None:
                machine = Machine(
                    machine_tag=values['machine_tag'],
                    serial_number=values['serial_number'],
                    hardware_type=hardware_type,
                    branch=branch,
                    department=department,
                )
                machine.full_clean()
                machine.save()

            now = timezone.now()
            issue = MachineIssue(
                issue_id=f'ISS-{uuid.uuid4().hex[:8].upper()}',
                machine=machine,
                branch=branch,
                department=department,
                recorded_by_officer=request.user,
                issue_status=MachineIssue.Status.RECORDED,
                summary=values['summary'],
                jira_reference=jira_reference,
                recorded_at=now,
                status_updated_at=now,
            )
            issue.full_clean()
            issue.save()
            IssueOfficerActivity.objects.create(
                issue=issue,
                officer=request.user,
                stage_touched=MachineIssue.Status.RECORDED,
                acted_at=now,
            )
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except IntegrityError:
        return JsonResponse(
            {'error': 'Could not record the machine issue.'},
            status=409,
        )

    return JsonResponse({'issue': _serialize_issue(issue)}, status=201)


@require_POST
@transaction.atomic
def update_issue_status(request, issue_id):
    """Advance an issue from recorded to progress, then from progress to dispatch."""
    if not request.user.is_authenticated:
        return _unauthorized()

    issue = get_object_or_404(
        MachineIssue.objects.select_for_update().select_related(
            'branch',
            'machine__hardware_type',
            'recorded_by_officer',
            'progressed_by_officer',
            'dispatched_by_officer',
        ),
        issue_id=issue_id,
    )
    next_status = request.POST.get('status', '')
    dispatch_note = request.POST.get('dispatch_note', '').strip()
    waybill_number = request.POST.get('waybill_number', '').strip()

    if (
        issue.issue_status == MachineIssue.Status.RECORDED
        and next_status == MachineIssue.Status.IN_PROGRESS
    ):
        issue.issue_status = next_status
        issue.progressed_by_officer = request.user
        issue.progress_at = timezone.now()
    elif (
        issue.issue_status == MachineIssue.Status.IN_PROGRESS
        and next_status == MachineIssue.Status.DISPATCH
    ):
        if not dispatch_note:
            return JsonResponse(
                {'error': 'Enter the work done note before dispatch.'},
                status=400,
            )
        if not waybill_number:
            return JsonResponse(
                {'error': 'Enter the waybill number before dispatch.'},
                status=400,
            )
        issue.issue_status = next_status
        issue.dispatch_note = dispatch_note
        issue.waybill_number = waybill_number
        issue.dispatched_by_officer = request.user
        issue.dispatch_at = timezone.now()
    else:
        return JsonResponse(
            {'error': 'The requested issue status transition is not allowed.'},
            status=409,
        )

    now = timezone.now()
    if next_status == MachineIssue.Status.IN_PROGRESS:
        now = issue.progress_at or now
    elif next_status == MachineIssue.Status.DISPATCH:
        now = issue.dispatch_at or now
    issue.status_updated_at = now
    update_fields = [
        'issue_status',
        'dispatch_note',
        'status_updated_at',
    ]
    if next_status == MachineIssue.Status.IN_PROGRESS:
        update_fields.append('progress_at')
        update_fields.append('progressed_by_officer')
    elif next_status == MachineIssue.Status.DISPATCH:
        update_fields.append('dispatch_at')
        update_fields.append('waybill_number')
        update_fields.append('dispatched_by_officer')
    issue.save(update_fields=update_fields)
    IssueOfficerActivity.objects.update_or_create(
        issue=issue,
        officer=request.user,
        defaults={'stage_touched': next_status, 'acted_at': now},
    )
    return JsonResponse({'issue': _serialize_issue(issue)})
