from django.conf import settings
from django.http import HttpResponse


def index(request):
    index_html_path = settings.BASE_DIR / 'static/frontend/index.html'
    if index_html_path.exists():
        with open(index_html_path, 'r', encoding='utf-8') as f:
            return HttpResponse(f.read(), content_type='text/html')
            
    return HttpResponse("Frontend build not found. Please run npm run build in frontend directory.", status=500)
