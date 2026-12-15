from django.shortcuts import redirect
from django.urls import reverse


class AuthRequiredMiddleware:
    """
    Middleware that redirects unauthenticated users trying to access 
    the main portal page without authentication.
    
    This approach is designed specifically for web-based frontend pages,
    not API endpoints which typically use IsAuthenticated permissions.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Only redirect if user isn't authenticated and trying to access main portal
        # Fix: Proper grouping of logical conditions using parentheses
        if (not request.user.is_authenticated and 
            (request.path == '/' or request.path.startswith('/cabal/') or 
             request.path.startswith('/portal'))):
            
            # Allow direct access to login page
            if not request.path.startswith('/login/'):
                return redirect(f'/login/?next={request.path}')
        
        response = self.get_response(request)
        return response