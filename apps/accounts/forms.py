from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User
class RegistrationForm(UserCreationForm):
    email=forms.EmailField(required=True)
    role=forms.ChoiceField(choices=[(User.Role.STUDENT,"Student"),(User.Role.PARENT,"Parent"),(User.Role.FACULTY,"Faculty")])
    class Meta:
        model=User
        fields=("username","first_name","last_name","email","phone","role","password1","password2")
