from django.db import models as m
from django.contrib.auth.models import User


class Organization(m.Model):
    created = m.DateField(null=True)
    accent = m.CharField(default="Indigo", max_length=16)
    suspended_by_operator = m.BooleanField(default=False)
    leave_types = m.CharField(default="Annual, Sick, Personal", max_length=200)
    plan = m.CharField(max_length=32, default="Starter")
    expires = m.DateField(null=True)
    retention = m.PositiveIntegerField(default=30)
    late_after = m.TimeField(null=True)
    monthly = m.BooleanField(default=False)
    manager_first = m.BooleanField(default=False)
    portal = m.URLField(blank=True)
    name = m.CharField(max_length=90)
    source_company = m.CharField(unique=True, max_length=100, null=True)
    seats = m.PositiveIntegerField(default=10)
    state = m.CharField(default="trial", max_length=20)
    export_enabled = m.BooleanField(default=False)
    allowance = m.PositiveIntegerField(default=18)
    cycle = m.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.name


class Member(m.Model):
    preferences = m.JSONField(default=dict)
    photo = m.BinaryField(null=True)
    onboarded = m.BooleanField(default=False)
    joined = m.DateField(null=True, blank=True)
    recruiting = m.CharField(max_length=20, blank=True)
    org = m.ForeignKey(Organization, on_delete=m.CASCADE)
    user = m.ForeignKey(User, on_delete=m.CASCADE)
    role = m.CharField(
        max_length=30,
        choices=[
            (x, x)
            for x in ["Owner", "HR Admin", "Payroll Admin", "Manager", "Employee"]
        ],
    )
    source_employee = m.CharField(max_length=100, null=True)
    manager = m.ForeignKey("self", null=True, on_delete=m.SET_NULL)
    department = m.CharField(max_length=70, blank=True)
    location = m.CharField(max_length=70, blank=True)
    title = m.CharField(max_length=80, blank=True)
    employment = m.CharField(max_length=30, default="Full time")
    status = m.CharField(max_length=20, default="Active")

    class Meta:
        unique_together = (("org", "user"), ("org", "source_employee"))
        indexes = [m.Index(fields=["org", "department", "status"])]

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class Leave(m.Model):
    category = m.CharField(max_length=60, default="Annual")
    imported_days = m.PositiveIntegerField(null=True)
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    start = m.DateField()
    end = m.DateField()
    state = m.CharField(max_length=20, default="Pending")

    @property
    def days(self):
        return (
            self.imported_days
            if self.imported_days is not None
            else (self.end - self.start).days + 1
        )

    class Meta:
        indexes = [m.Index(fields=["person", "state", "start"])]


class Punch(m.Model):
    coordinates = m.JSONField(default=dict)
    source = m.CharField(max_length=20, default="Web")
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    day = m.DateField()
    arrival = m.DateTimeField()
    departure = m.DateTimeField(null=True)

    class Meta:
        unique_together = ("person", "day")


class Run(m.Model):
    org = m.ForeignKey(Organization, on_delete=m.CASCADE)
    period = m.CharField(max_length=7)
    final = m.BooleanField(default=False)

    class Meta:
        unique_together = ("org", "period")


class Line(m.Model):
    breakdown = m.JSONField(default=dict)
    snapshot = m.JSONField(default=dict)
    run = m.ForeignKey(Run, on_delete=m.CASCADE)
    person = m.ForeignKey(Member, on_delete=m.PROTECT)
    gross = m.DecimalField(max_digits=15, decimal_places=2)
    deductions = m.DecimalField(max_digits=15, decimal_places=2)
    employer = m.DecimalField(max_digits=15, decimal_places=2)
    issue = m.CharField(max_length=200, blank=True)

    @property
    def net(self):
        return self.gross - self.deductions

    @property
    def problem(self):
        if self.gross <= 0 or self.net < 0 or min(self.deductions, self.employer) < 0:
            return "Check gross pay and deductions in the salary ledger."
        from django.conf import settings
        from .india import reconciled

        if (
            not self.issue
            and getattr(settings, "STRICT_PAYROLL", False)
            and not self.run.final
            and not reconciled(self)
        ):
            return "Review India components and reconcile salary and taxes."
        return self.issue

    class Meta:
        unique_together = ("run", "person")


class Event(m.Model):
    actor = m.ForeignKey(Member, on_delete=m.PROTECT)
    action = m.CharField(max_length=250)
    created = m.DateTimeField(auto_now_add=True)


class Invite(m.Model):
    target = m.ForeignKey(Member, on_delete=m.CASCADE, null=True)
    org = m.ForeignKey(Organization, on_delete=m.CASCADE)
    email = m.EmailField()
    sent = m.DateTimeField(auto_now_add=True)
    accepted = m.BooleanField(default=False)


class Holiday(m.Model):
    org = m.ForeignKey(Organization, on_delete=m.CASCADE)
    day = m.DateField()
    name = m.CharField(max_length=70)

    class Meta:
        unique_together = ("org", "day")


class DayRecord(m.Model):
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    day = m.DateField()
    status = m.CharField(max_length=32)
    reason = m.CharField(max_length=250)

    class Meta:
        unique_together = ("person", "day")


class Opening(m.Model):
    department = m.CharField(max_length=70, blank=True)
    recruiter = m.ForeignKey(Member, on_delete=m.SET_NULL, null=True, related_name="+")
    org = m.ForeignKey(Organization, on_delete=m.CASCADE)
    title = m.CharField(max_length=120)
    manager = m.ForeignKey(Member, null=True, on_delete=m.SET_NULL, related_name="+")
    interviewer = m.ForeignKey(
        Member, null=True, on_delete=m.SET_NULL, related_name="+"
    )
    active = m.BooleanField(default=True)

    def __str__(self):
        return self.title


STAGES = (
    "Applied",
    "Screening",
    "Assessment",
    "Interview",
    "Offer",
    "Hired",
    "Declined",
)


class Applicant(m.Model):
    applied = m.DateField(null=True)
    tags = m.CharField(max_length=90, blank=True)
    source = m.CharField(max_length=60, blank=True)
    job = m.ForeignKey(Opening, on_delete=m.CASCADE)
    name = m.CharField(max_length=120)
    email = m.EmailField()
    stage = m.CharField(max_length=30, default="Applied")

    class Meta:
        unique_together = ("job", "email")
        indexes = [m.Index(fields=["job", "stage"])]


class Note(m.Model):
    actor = m.ForeignKey(Member, on_delete=m.PROTECT)
    candidate = m.ForeignKey(Applicant, on_delete=m.CASCADE)
    kind = m.CharField(max_length=30)
    body = m.TextField()
    created = m.DateTimeField(auto_now_add=True)


class Document(m.Model):
    owner = m.ForeignKey(Member, on_delete=m.CASCADE)
    person = m.ForeignKey(Member, null=True, on_delete=m.CASCADE, related_name="+")
    candidate = m.ForeignKey(Applicant, null=True, on_delete=m.CASCADE)
    title = m.CharField(max_length=100)
    data = m.BinaryField()


class Report(m.Model):
    owner = m.ForeignKey(Member, on_delete=m.CASCADE)
    department = m.CharField(max_length=70, blank=True)
    dataset = m.CharField(max_length=30)
    daily = m.BooleanField(default=False)
    last = m.DateField(null=True)


class Snapshot(m.Model):
    report = m.ForeignKey(Report, on_delete=m.CASCADE)
    created = m.DateField(auto_now_add=True)
    data = m.JSONField()


class SecondFactor(m.Model):
    user = m.OneToOneField(User, on_delete=m.CASCADE)


class Subscription(m.Model):
    org = m.ForeignKey(Organization, on_delete=m.PROTECT)
    external = m.CharField(max_length=100, unique=True)
    plan = m.CharField(max_length=32)
    annual = m.BooleanField(default=False)
    state = m.CharField(max_length=30, default="created")
    url = m.URLField()
    changed = m.BigIntegerField(default=0)
    paid_until = m.DateField(null=True)

    class Meta:
        indexes = [m.Index(fields=["org", "state"])]


class Payment(m.Model):
    subscription = m.ForeignKey(Subscription, on_delete=m.PROTECT)
    external = m.CharField(max_length=100, unique=True)
    paise = m.PositiveBigIntegerField()
    received = m.DateTimeField(auto_now_add=True)


class Hook(m.Model):
    event = m.CharField(max_length=150, unique=True)
    created = m.DateTimeField(auto_now_add=True)


class Ticket(m.Model):
    author = m.ForeignKey(Member, on_delete=m.PROTECT)
    subject = m.CharField(max_length=120)
    body = m.TextField()
    response = m.TextField(blank=True)
    closed = m.BooleanField(default=False)
    created = m.DateTimeField(auto_now_add=True)


class Activity(m.Model):
    operator = m.ForeignKey(User, on_delete=m.PROTECT)
    org = m.ForeignKey(Organization, on_delete=m.PROTECT)
    action = m.CharField(max_length=200)
    created = m.DateTimeField(auto_now_add=True)


class Notice(m.Model):
    mail_state = m.CharField(max_length=16, default="off", db_index=True)
    attempts = m.PositiveSmallIntegerField(default=0)
    retry_at = m.DateTimeField(null=True)
    recipient = m.PositiveBigIntegerField(null=True)
    workspace = m.PositiveBigIntegerField(null=True)
    reminder = m.CharField(max_length=120, unique=True, null=True)
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    title = m.CharField(max_length=120)
    body = m.TextField()
    seen = m.BooleanField(default=False)
    created = m.DateTimeField(auto_now_add=True)
    delivery = m.CharField(max_length=20, default="off")

    class Meta:
        indexes = [m.Index(fields=["person", "seen", "created"])]


class Shift(m.Model):
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    day = m.DateField()
    start = m.TimeField()
    end = m.TimeField()

    class Meta:
        unique_together = ("person", "day")


class Expense(m.Model):
    person = m.ForeignKey(Member, on_delete=m.PROTECT)
    amount = m.DecimalField(max_digits=12, decimal_places=2)
    purpose = m.CharField(max_length=150)
    day = m.DateField()
    state = m.CharField(default="Pending", max_length=20)
    decided_by = m.ForeignKey(Member, on_delete=m.PROTECT, null=True, related_name="+")


class Goal(m.Model):
    person = m.ForeignKey(Member, on_delete=m.CASCADE)
    objective = m.CharField(max_length=160)
    result = m.CharField(max_length=160)
    progress = m.PositiveSmallIntegerField(default=0)
    due = m.DateField()
    review = m.TextField(blank=True)
    reviewer = m.ForeignKey(Member, on_delete=m.PROTECT, null=True, related_name="+")


class Authenticator(m.Model):
    user = m.OneToOneField(User, on_delete=m.CASCADE)
    secret = m.BinaryField()
    step = m.BigIntegerField(default=-1)


class Window(m.Model):
    key = m.CharField(primary_key=True, max_length=64)
    count = m.PositiveIntegerField(default=0)
    expires = m.BigIntegerField(db_index=True)


class Invoice(m.Model):
    payment = m.OneToOneField(Payment, on_delete=m.PROTECT)
    number = m.CharField(max_length=40, unique=True)
    document = m.BinaryField()
    checksum = m.CharField(max_length=64)
    created = m.DateTimeField(auto_now_add=True)
