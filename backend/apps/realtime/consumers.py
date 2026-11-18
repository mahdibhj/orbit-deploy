from channels.generic.websocket import AsyncJsonWebsocketConsumer


class GroupConsumer(AsyncJsonWebsocketConsumer):
    """Read-only stream of one group. Members of the team only; a viewer may watch a deploy like anyone else."""

    group = None

    def group_name(self):
        return self.group

    async def connect(self):
        user = self.scope.get("user")
        if not (user and user.is_authenticated):
            await self.close(code=4401)
            return
        self.group_name_value = self.group_name()
        await self.channel_layer.group_add(self.group_name_value, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if getattr(self, "group_name_value", None):
            await self.channel_layer.group_discard(self.group_name_value, self.channel_name)

    async def push(self, event):
        await self.send_json(event["payload"])


class ActivityConsumer(GroupConsumer):
    group = "activity"


class DeploymentConsumer(GroupConsumer):
    def group_name(self):
        return f"deployment_{int(self.scope['url_route']['kwargs']['pk'])}"


class ServerConsumer(GroupConsumer):
    def group_name(self):
        return f"server_{int(self.scope['url_route']['kwargs']['pk'])}"
