
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import QuestionViewSet, generate_question

router = DefaultRouter()
router.register(r"questions", QuestionViewSet, basename="question")

urlpatterns = [
    # Custom endpoint for AI question generation
    path(
        "questions/generate/",
        generate_question,
        name="generate-question",
    ),

    # Standard question CRUD endpoints
    path("", include(router.urls)),
]
