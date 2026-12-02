import os

from workers import WorkerEntrypoint, wsgi

os.environ["BOUMEDIANI_CLOUDFLARE_WORKER"] = "1"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "boumediani.settings")

from boumediani.wsgi import application


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await wsgi.fetch(application, request, self.env)
