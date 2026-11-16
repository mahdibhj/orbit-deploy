from rest_framework.decorators import api_view
from rest_framework.response import Response

from .journal import serialize
from .models import Event


@api_view(["GET"])
def events(request):
    qs = Event.objects.select_related("actor")
    if project := request.query_params.get("project"):
        qs = qs.filter(project_id=project)
    if target_type := request.query_params.get("target_type"):
        qs = qs.filter(target_type=target_type, target_id=request.query_params.get("target_id", ""))
    if level := request.query_params.get("level"):
        qs = qs.filter(level=level)
    limit = min(int(request.query_params.get("limit", 50)), 200)
    return Response([serialize(e) for e in qs[:limit]])
