from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import View

class CabalView(View):
    def get(self, request):
        # Check if user is authenticated or not
        if not request.user.is_authenticated:
            return redirect(f'/plugin/cabal/login/?next={request.path}')
        
        # User is authenticated, render the main page
        return render(request, 'cabal/cabal.html')


def login_view(request):
    """Display the login page"""
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            # Redirect to the main portal
            return redirect('cabal:portal')
        else:
            # Return an 'invalid login' error message
            return render(request, 'cabal/auth/login.html', {
                'error': 'Invalid username or password'
            })
    
    # For GET requests, just show the login form
    return render(request, 'cabal/auth/login.html')


def logout_view(request):
    """Log out the user"""
    logout(request)
    # Redirect to portal after logout 
    return HttpResponseRedirect(reverse('cabal:portal'))