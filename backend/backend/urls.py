"""
URL configuration for backend project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.http import Http404, HttpResponseNotFound


def google_route(view):
    def guarded(request, *args, **kwargs):
        if not settings.GOOGLE_LOGIN_ENABLED:
            raise Http404
        return view(request, *args, **kwargs)
    return guarded


def accounts_unavailable(request):
    return HttpResponseNotFound()


from web.views.google import (
    google_bridge,
    google_callback,
    google_connect_start,
    google_reauth_start,
    google_start,
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/google/login/', google_route(google_start), name='google_login'),
    path('accounts/google/connect/', google_route(google_connect_start), name='google_connect'),
    path('accounts/google/reauth/', google_route(google_reauth_start), name='google_reauth'),
    path('accounts/google/login/callback/', google_route(google_callback), name='google_callback'),
    re_path(r'^accounts/', accounts_unavailable, name='accounts_unavailable'),
    path('api/user/account/google/bridge/', google_route(google_bridge), name='google_bridge'),
    path('', include('web.urls')),  # 引入web应用的路由
]

# 仅限开发阶段使用。生产阶段需要在nginx里配置。
# MEDIA_ROOT 为空（USE_GCS=True）时 Django 会把它当作当前工作目录，绝不能挂载 /media/
if settings.DEBUG:
    urlpatterns += static(
        '/assets/',
        document_root=settings.BASE_DIR / 'static/frontend/assets'
    )
    if settings.MEDIA_ROOT:
        urlpatterns += static(
            '/media/',
            document_root=settings.MEDIA_ROOT
        )


