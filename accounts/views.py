from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView

from .forms import EmailAuthenticationForm, SignUpForm


class SignUpView(CreateView):
    form_class = SignUpForm
    template_name = "registration/signup.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def get_next_url(self):
        """The same-site page to return to after sign-up (from ?next=), or "" if none or unsafe."""
        url = self.request.POST.get("next") or self.request.GET.get("next", "")
        safe = url_has_allowed_host_and_scheme(
            url, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()
        )
        return url if safe else ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.get_next_url()
        return context

    def form_valid(self, form):
        user = form.save()
        login(self.request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect(self.get_next_url() or "home")


class EmailLoginView(LoginView):
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


class OrganizersView(UserPassesTestMixin, View):
    """Staff only (#81): make an existing user an organizer, or take the role away again.

    Organizers can create dinners and run their own. They are never staff, so the Django
    admin stays closed to them. Removing the role stops their access to every dinner at
    once; the dinners themselves stay.
    """

    raise_exception = True  # participants and anonymous visitors get 403, not a login redirect

    def test_func(self):
        user = self.request.user
        return user.is_authenticated and user.is_active and user.is_staff

    def page(self, request, email=""):
        organizers = get_user_model().objects.filter(is_organizer=True).order_by("email")
        return render(request, "accounts/organizers.html", {"organizers": organizers, "email": email})

    def get(self, request):
        return self.page(request)

    def post(self, request):
        User = get_user_model()
        action = request.POST.get("action")
        if action == "add":
            email = request.POST.get("email", "").strip().lower()
            user = None if "\x00" in email else User.objects.filter(email=email).first()
            if user is None:
                messages.error(request, "There is no account with that email address. They need to sign up first.")
                return self.page(request, email)
            if user.is_staff:
                messages.error(request, f"{user.email} is on our team (staff) and already runs every dinner.")
                return self.page(request, email)
            if user.is_organizer:
                messages.info(request, f"{user.email} is already an organizer.")
            else:
                user.is_organizer = True
                user.save(update_fields=["is_organizer"])
                messages.success(request, f"{user.email} is now an organizer.")
        elif action == "remove":
            raw = request.POST.get("user", "")
            pk = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 10 else None
            user = User.objects.filter(pk=pk, is_organizer=True).first() if pk is not None else None
            if user is None:
                messages.error(request, "That person is not an organizer.")
            else:
                user.is_organizer = False
                user.save(update_fields=["is_organizer"])
                messages.success(request, f"{user.email} is no longer an organizer.")
        else:
            return HttpResponseBadRequest("Unknown action.")
        return redirect("organizers")
