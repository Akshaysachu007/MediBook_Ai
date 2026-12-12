"""Authentication and current-user API views."""

from django.conf import settings
from django.middleware.csrf import get_token
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import User
from .serializers import (
    LoginSerializer,
    LogoutSerializer,
    MeUpdateSerializer,
    RegisterSerializer,
    TokenRefreshInputSerializer,
    UserSerializer,
)
from .services import (
    authenticate_user,
    clear_auth_cookies,
    logout_user,
    refresh_auth_tokens,
    register_patient,
    set_auth_cookies,
    update_user_profile,
)


class RegisterView(APIView):
    """Register a new patient account."""

    permission_classes = [AllowAny]
    throttle_scope = "register"

    @extend_schema(
        request=RegisterSerializer,
        responses={201: UserSerializer},
        tags=["Authentication"],
        summary="Register a new patient account",
    )
    def post(self, request: Request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = register_patient(**serializer.validated_data)
        user = User.objects.select_related("patient_profile").get(pk=user.pk)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """Authenticate user and issue JWT tokens in HTTP-only cookies."""

    permission_classes = [AllowAny]
    throttle_scope = "login"

    @extend_schema(
        request=LoginSerializer,
        responses={200: UserSerializer},
        tags=["Authentication"],
        summary="Log in with email and password",
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user, tokens = authenticate_user(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
            request=request,
        )
        user = User.objects.select_related("patient_profile").get(pk=user.pk)

        # Ensure CSRF cookie is set for subsequent cookie-authenticated requests
        get_token(request)

        response = Response(
            {
                "user": UserSerializer(user).data,
                "access": tokens["access"],
            },
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(response, tokens["access"], tokens["refresh"])
        return response


class LogoutView(APIView):
    """Blacklist refresh token and clear authentication cookies."""

    permission_classes = [AllowAny]

    @extend_schema(
        request=LogoutSerializer,
        responses={200: OpenApiResponse(description="Logged out successfully")},
        tags=["Authentication"],
        summary="Log out and invalidate refresh token",
    )
    def post(self, request: Request) -> Response:
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        raw_refresh = serializer.validated_data.get("refresh") or request.COOKIES.get(
            settings.JWT_AUTH_REFRESH_COOKIE
        )
        logout_user(raw_refresh_token=raw_refresh)

        response = Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)
        clear_auth_cookies(response)
        return response


class TokenRefreshView(APIView):
    """Rotate refresh token and issue a new access token."""

    permission_classes = [AllowAny]

    @extend_schema(
        request=TokenRefreshInputSerializer,
        responses={200: OpenApiResponse(description="Token refreshed successfully")},
        tags=["Authentication"],
        summary="Refresh access and refresh tokens",
    )
    def post(self, request: Request) -> Response:
        serializer = TokenRefreshInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        raw_refresh = serializer.validated_data.get("refresh") or request.COOKIES.get(
            settings.JWT_AUTH_REFRESH_COOKIE
        )
        if not raw_refresh:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        tokens = refresh_auth_tokens(raw_refresh_token=raw_refresh)
        response = Response(
            {"access": tokens["access"]},
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(response, tokens["access"], tokens["refresh"])
        return response


class MeView(APIView):
    """Retrieve or update the currently authenticated user's profile."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: UserSerializer},
        tags=["Authentication"],
        summary="Get current authenticated user",
    )
    def get(self, request: Request) -> Response:
        user = User.objects.select_related("patient_profile").get(pk=request.user.pk)
        return Response(UserSerializer(user).data, status=status.HTTP_200_OK)

    @extend_schema(
        request=MeUpdateSerializer,
        responses={200: UserSerializer},
        tags=["Authentication"],
        summary="Update current authenticated user profile",
    )
    def patch(self, request: Request) -> Response:
        serializer = MeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        validated = dict(serializer.validated_data)
        profile_data = validated.pop("patient_profile", None)

        user = update_user_profile(
            user=request.user,
            user_data=validated,
            profile_data=profile_data,
        )
        user = User.objects.select_related("patient_profile").get(pk=user.pk)
        return Response(UserSerializer(user).data, status=status.HTTP_200_OK)
