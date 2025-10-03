import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'crypto_backend.settings')

app = Celery(
    'crypto_backend',
    broker=os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0'),
    backend=os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379/1')
)

app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
