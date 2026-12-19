"""HTTP views and JSON API endpoints for authentication and issue tracking."""

import csv
import re
import uuid
from datetime import date
from io import StringIO

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import HttpResponse, JsonResponse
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


def _normalize_issue_status(status):
    """Normalize legacy database status values for the application."""

    if status in {'Pending', 'Working On', 'Issue in Progress', 'In Progress'}:
        return 'Issue in Progress'
    if status == 'Dispatch':
        return 'Dispatch'
    return 'Recorded'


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
        'issueStatus': _normalize_issue_status(issue.issue_status),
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


def _get_filtered_issue_queryset(request):
    """Apply dashboard filters in Django before data leaves the server."""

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
    )

    branch = request.GET.get('branch', '').strip()
    if branch and branch != 'ALL':
        queryset = queryset.filter(branch__branch_name=branch)

    officer = request.GET.get('officer', '').strip()
    if officer and officer != 'ALL':
        officer_name = request.user.name if officer == 'MY_ISSUES' else officer
        queryset = queryset.filter(
            Q(recorded_by_officer__name__iexact=officer_name)
            | Q(progressed_by_officer__name__iexact=officer_name)
            | Q(dispatched_by_officer__name__iexact=officer_name)
            | Q(officer_activities__officer__name__iexact=officer_name)
        ).distinct()

    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    if start_date:
        queryset = queryset.filter(recorded_at__date__gte=start_date)
    if end_date:
        queryset = queryset.filter(recorded_at__date__lte=end_date)

    hardware_type = request.GET.get('hardware_type', '').strip()
    if hardware_type and hardware_type != 'ALL':
        queryset = queryset.filter(machine__hardware_type__type_name=hardware_type)

    issue_status = request.GET.get('issue_status', '').strip()
    if issue_status and issue_status != 'ALL':
        normalized_statuses = {
            'Recorded': [MachineIssue.Status.RECORDED],
            'Issue in Progress': [
                MachineIssue.Status.IN_PROGRESS,
                'Pending',
                'Working On',
                'In Progress',
            ],
            'Dispatch': [MachineIssue.Status.DISPATCH],
        }.get(issue_status, [issue_status])
        queryset = queryset.filter(issue_status__in=normalized_statuses)

    search = request.GET.get('search', '').strip()
    if search:
        queryset = queryset.filter(
            Q(issue_id__icontains=search)
            | Q(machine__machine_tag__icontains=search)
            | Q(machine__serial_number__icontains=search)
            | Q(machine__hardware_type__type_name__icontains=search)
            | Q(branch__branch_name__icontains=search)
            | Q(department__icontains=search)
            | Q(recorded_by_officer__name__icontains=search)
            | Q(progressed_by_officer__name__icontains=search)
            | Q(dispatched_by_officer__name__icontains=search)
            | Q(officer_activities__officer__name__icontains=search)
            | Q(issue_status__icontains=search)
            | Q(summary__icontains=search)
            | Q(dispatch_note__icontains=search)
            | Q(jira_reference__icontains=search)
            | Q(waybill_number__icontains=search)
        ).distinct()

    return queryset.order_by('-recorded_at')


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

    for parameter in ('start_date', 'end_date'):
        value = request.GET.get(parameter, '').strip()
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                return JsonResponse(
                    {'error': f'{parameter} must use YYYY-MM-DD format.'},
                    status=400,
                )

    has_filters = any(
        request.GET.get(parameter, '').strip()
        for parameter in (
            'branch',
            'officer',
            'start_date',
            'end_date',
            'hardware_type',
            'issue_status',
            'search',
        )
    )
    if has_filters:
        issues = [
            _serialize_issue(issue)
            for issue in _get_filtered_issue_queryset(request)
        ]
        return JsonResponse({
            'issues': issues,
            'branches': _get_branches(),
        })

    return JsonResponse({
        'issues': _get_issues(),
        'branches': _get_branches(),
    })


@require_GET
def export_machine_issues_csv(request):
    """Export the current dashboard filters as a CSV file."""

    if not request.user.is_authenticated:
        return _unauthorized()

    for parameter in ('start_date', 'end_date'):
        value = request.GET.get(parameter, '').strip()
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                return JsonResponse(
                    {'error': f'{parameter} must use YYYY-MM-DD format.'},
                    status=400,
                )

    issues = _get_filtered_issue_queryset(request)
    issue_count = issues.count()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Issue ID',
        'Recorded Date',
        'Progress Date',
        'Dispatch Date',
        'Status',
        'Status Updated At',
        'Branch',
        'Department',
        'Machine Tag',
        'Serial Number',
        'Hardware Type',
        'Jira Reference',
        'Waybill Number',
        'Issue Details',
        'Work done note',
        'Recorded Officer',
        'Progress Officer',
        'Dispatch Officer',
    ])

    for issue in issues.select_related(
        'branch',
        'machine__hardware_type',
        'recorded_by_officer',
        'progressed_by_officer',
        'dispatched_by_officer',
    ):
        status = _normalize_issue_status(issue.issue_status)
        writer.writerow([
            issue.issue_id,
            issue.recorded_at.strftime('%Y-%m-%d %H:%M:%S'),
            issue.progress_at.strftime('%Y-%m-%d %H:%M:%S') if issue.progress_at else '',
            issue.dispatch_at.strftime('%Y-%m-%d %H:%M:%S') if issue.dispatch_at else '',
            status,
            issue.status_updated_at.strftime('%Y-%m-%d %H:%M:%S'),
            issue.branch.branch_name,
            issue.department if issue.branch.branch_name == 'Head Office' else '',
            issue.machine.machine_tag,
            issue.machine.serial_number,
            issue.machine.hardware_type.type_name,
            issue.jira_reference,
            issue.waybill_number,
            issue.summary,
            issue.dispatch_note,
            issue.recorded_by_officer.name,
            issue.progressed_by_officer.name if issue.progressed_by_officer else '',
            issue.dispatched_by_officer.name if issue.dispatched_by_officer else '',
        ])

    branch = request.GET.get('branch', '').strip() or 'ALL'
    branch_slug = (
        'all-branches'
        if branch == 'ALL'
        else re.sub(r'[^a-z0-9]+', '-', branch.lower()).strip('-')
    )
    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()
    if start_date and end_date:
        date_slug = f'-{start_date}-to-{end_date}'
    elif start_date:
        date_slug = f'-from-{start_date}'
    elif end_date:
        date_slug = f'-to-{end_date}'
    else:
        date_slug = f'-{timezone.localdate().strftime("%Y-%m-%d")}'

    response = HttpResponse(
        '\ufeff' + output.getvalue(),
        content_type='text/csv; charset=utf-8',
    )
    filename = f'adb-machines-issues-dashboard-{branch_slug}{date_slug}.csv'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['X-Export-Count'] = str(issue_count)
    return response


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
    values['serial_number'] = values['serial_number'].upper()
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
