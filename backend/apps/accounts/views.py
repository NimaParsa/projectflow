from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.audit import service as audit

from .serializers import ChangePasswordSerializer, UserSerializer


User = get_user_model()


class LoginView(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def throttled(self, request, wait):
        # Brute-force attempts that hit the rate limit must stay visible in the audit trail.
        audit.record(action="auth.login_throttled", entity_type="user", request=request,
                     metadata={"username": str(request.data.get("username", ""))[:150] if hasattr(request.data, "get") else ""})
        super().throttled(request, wait)

    def post(self, request, *args, **kwargs):
        username = str(request.data.get("username", ""))[:150] if hasattr(request.data, "get") else ""
        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:  # also covers InvalidToken
            audit.record(action="auth.login_failed", entity_type="user", request=request, metadata={"username": username})
            raise
        user = User.objects.filter(username=username).first()
        if user is not None:
            audit.record(action="auth.login", entity_type="user", entity_id=user.id, actor=user, request=request)
        return response


class RefreshView(TokenRefreshView):
    pass


class LogoutView(APIView):
    def post(self, request):
        token = request.data.get("refresh")
        if not token:
            return Response({"error": {"code": "VALIDATION_ERROR", "message": "refresh is required.",
                                       "details": {"refresh": ["This field is required."]}}}, status=400)
        try:
            RefreshToken(token).blacklist()
        except TokenError:
            return Response({"error": {"code": "INVALID_TOKEN", "message": "Invalid token.", "details": {}}}, status=400)
        audit.record(action="auth.logout", entity_type="user", entity_id=request.user.id, actor=request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        s = UserSerializer(request.user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)


class ChangePasswordView(APIView):
    def post(self, request):
        s = ChangePasswordSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        request.user.set_password(s.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
