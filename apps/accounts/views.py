from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import render,redirect
from .forms import RegistrationForm
def register(request):
    if request.method=="POST":
        form=RegistrationForm(request.POST)
        if form.is_valid():
            user=form.save()
            messages.success(request,"Account created. You can now sign in.")
            return redirect("login")
    else: form=RegistrationForm()
    return render(request,"registration/register.html",{"form":form})
@login_required
def profile(request):
    return render(request,"accounts/profile.html")
