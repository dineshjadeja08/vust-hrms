from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Organization, Leave


class Signup(UserCreationForm):
    company = forms.CharField(max_length=90)
    email = forms.EmailField()


class Request(forms.ModelForm):
    category = forms.ChoiceField(required=False, label="Leave category")

    def __init__(self, *args, org, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = [
            (x.strip(), x.strip()) for x in org.leave_types.split(",") if x.strip()
        ]

    class Meta:
        model = Leave
        fields = ["start", "end"]
        widgets = {x: forms.DateInput(attrs={"type": "date"}) for x in fields}

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            raise forms.ValidationError("End date must be on or after the start date.")
        return data


class Setup(forms.ModelForm):
    name = forms.CharField(max_length=90)
    cycle = forms.CharField(max_length=40, label="Pay cycle")
    department = forms.CharField(max_length=70)

    class Meta:
        model = Organization
        fields = ["name", "allowance", "cycle"]
        labels = {"allowance": "Annual calendar days", "cycle": "Pay cycle"}
