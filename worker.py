from workers import WorkerEntrypoint, Response

class Default(WorkerEntrypoint):
    async def fetch(self, request):
        result = await self.env.DB.prepare(
            "SELECT 1 AS connected"
        ).first()

        return Response(
            "VDMS D1 Database Connected Successfully"
        )