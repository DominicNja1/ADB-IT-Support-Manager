"""Database models for officers, branches, machines, issues, and issue activity."""

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class ITSupportOfficerManager(BaseUserManager):
    """Create officers and superusers with normalized email addresses."""

    use_in_migrations = True

    def create_user(self, email, name, role, password=None, **extra_fields):
        if not email:
            raise ValueError('An email address is required.')
        officer = self.model(
            email=self.normalize_email(email),
            name=name,
            role=role,
            **extra_fields,
        )
        officer.set_password(password)
        officer.save(using=self._db)
        return officer

    def create_superuser(self, email, name, role, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        if not extra_fields['is_staff']:
            raise ValueError('A superuser must have is_staff=True.')
        if not extra_fields['is_superuser']:
            raise ValueError('A superuser must have is_superuser=True.')
        return self.create_user(email, name, role, password, **extra_fields)


class ITSupportOfficer(AbstractBaseUser, PermissionsMixin):
    """Authenticated IT support officer account."""

    officer_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=100)
    password = models.CharField(max_length=128, db_column='password_hash')
    created_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name', 'role']

    objects = ITSupportOfficerManager()

    class Meta:
        db_table = 'it_support_officer'

    def __str__(self):
        return self.name

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name.split()[0]


class Region(models.Model):
    """Geographic region containing branches and agencies."""

    region_id = models.AutoField(primary_key=True)
    region_name = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = 'region'
        ordering = ['region_name']

    def __str__(self):
        return self.region_name


class Branch(models.Model):
    """Bank branch or agency where machines and issues are assigned."""

    class LocationType(models.TextChoices):
        BRANCH = 'Branch', 'Branch'
        AGENCY = 'Agency', 'Agency'

    branch_id = models.AutoField(primary_key=True)
    branch_name = models.CharField(max_length=120, unique=True)
    is_head_office = models.BooleanField(default=False)
    region = models.ForeignKey(
        Region,
        on_delete=models.PROTECT,
        related_name='branches',
        null=True,
        blank=True,
    )
    location_type = models.CharField(
        max_length=10,
        choices=LocationType.choices,
        default=LocationType.BRANCH,
    )

    class Meta:
        db_table = 'branch'
        ordering = ['branch_name']

    def __str__(self):
        return self.branch_name


class HardwareType(models.Model):
    """Supported hardware category used by issue records."""

    hardware_type_id = models.AutoField(primary_key=True)
    type_name = models.CharField(max_length=32, unique=True)

    class Meta:
        db_table = 'hardware_type'
        ordering = ['type_name']

    def __str__(self):
        return self.type_name


class Machine(models.Model):
    """Physical machine identified by tag, serial number, branch, and hardware type."""

    machine_id = models.AutoField(primary_key=True)
    machine_tag = models.CharField(max_length=64)
    serial_number = models.CharField(max_length=64)
    hardware_type = models.ForeignKey(
        HardwareType,
        on_delete=models.PROTECT,
        related_name='machines',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name='machines',
    )
    department = models.CharField(max_length=120, blank=True)

    class Meta:
        db_table = 'machine'
        ordering = ['machine_tag']

    def clean(self):
        if (
            self.branch_id
            and self.branch.is_head_office
            and not (self.department or '').strip()
        ):
            raise ValidationError(
                {'department': 'Department is required for Head Office machines.'}
            )

    def __str__(self):
        return self.machine_tag


class MachineIssue(models.Model):
    """Machine fault record and its recorded, progress, and dispatch lifecycle."""

    class Status(models.TextChoices):
        RECORDED = 'Recorded', 'Recorded'
        IN_PROGRESS = 'Issue in Progress', 'Issue in Progress'
        DISPATCH = 'Dispatch', 'Dispatch'

    issue_id = models.CharField(max_length=20, primary_key=True)
    machine = models.ForeignKey(
        Machine,
        on_delete=models.PROTECT,
        related_name='issues',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name='machine_issues',
    )
    department = models.CharField(max_length=120, blank=True)
    recorded_by_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='recorded_machine_issues',
    )
    progressed_by_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='progressed_machine_issues',
        null=True,
        blank=True,
    )
    dispatched_by_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='dispatched_machine_issues',
        null=True,
        blank=True,
    )
    issue_status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.RECORDED,
    )
    summary = models.TextField()
    dispatch_note = models.TextField(blank=True)
    waybill_number = models.CharField(max_length=100, blank=True, default='')
    jira_reference = models.CharField(max_length=100, blank=True, default='')
    recorded_at = models.DateTimeField(default=timezone.now)
    progress_at = models.DateTimeField(null=True, blank=True)
    dispatch_at = models.DateTimeField(null=True, blank=True)
    status_updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'machine_issue'
        ordering = ['-recorded_at']
        indexes = [
            models.Index(fields=['branch', 'issue_status']),
            models.Index(fields=['machine', 'recorded_at']),
        ]

    def clean(self):
        if (
            self.machine_id
            and self.branch_id
            and self.machine.branch_id != self.branch_id
        ):
            raise ValidationError(
                {'branch': 'Issue branch must match the machine branch.'}
            )
        if (
            self.branch_id
            and self.branch.is_head_office
            and not (self.department or '').strip()
        ):
            raise ValidationError(
                {'department': 'Department is required for Head Office issues.'}
            )

    def __str__(self):
        return f'{self.issue_id} - {self.machine.machine_tag}'


class IssueOfficerActivity(models.Model):
    """Officer work activity recorded at each issue lifecycle stage."""

    pk = models.CompositePrimaryKey('issue', 'officer')
    issue = models.ForeignKey(
        MachineIssue,
        db_column='issue_id',
        on_delete=models.CASCADE,
        related_name='officer_activities',
    )
    officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        db_column='officer_id',
        on_delete=models.CASCADE,
        related_name='issue_activities',
    )
    stage_touched = models.CharField(
        max_length=32,
        choices=MachineIssue.Status.choices,
        default=MachineIssue.Status.RECORDED,
    )
    acted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'issue_officer_activity'

    def __str__(self):
        return f'{self.issue_id} - {self.officer_id} ({self.stage_touched})'
