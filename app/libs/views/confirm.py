"""
A confirm / cancel step for destructive actions. Nothing happens until the person presses the confirm button.

    view = ConfirmView(delete_it, confirm_label="Delete depot", done=log_it)
    await Responder(interaction).send("Delete depot X?", view=view)

`action` runs when confirmed and returns the text that replaces the prompt. It can raise FormError to refuse
(the text is shown instead and nothing else runs). `done` runs after the reply, for logging and panel refreshes.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord
from discord import ui

from app.libs.views.forms import FormError
from app.libs.views.views import BaseView

ConfirmAction = Callable[[discord.Interaction], Awaitable[str]]
ConfirmDone = Callable[[discord.Interaction], Awaitable[None]]

CONFIRM_SECONDS = 60.0


class ConfirmView(BaseView):
    def __init__(
            self,
            action: ConfirmAction,
            *,
            confirm_label: str = "Delete",
            done: ConfirmDone | None = None,
            timeout: float = CONFIRM_SECONDS,
    ):
        super().__init__(timeout=timeout)
        self._action = action
        self._done = done
        self._used = False

        confirm = ui.Button(label=confirm_label, style=discord.ButtonStyle.danger)
        confirm.callback = self._on_confirm
        cancel = ui.Button(label="Cancel", style=discord.ButtonStyle.secondary)
        cancel.callback = self._on_cancel
        self.add_item(cancel)  # the safe choice first, the destructive one last
        self.add_item(confirm)

    async def _on_confirm(self, interaction: discord.Interaction):
        # A double click must not run the action (and its logging) twice.
        if self._used:
            await interaction.response.defer()
            return
        self._used = True
        self.stop()

        run_done = True
        try:
            text = await self._action(interaction)
        except FormError as error:
            text = str(error)
            run_done = False
        await interaction.response.edit_message(content=text, view=None)
        if run_done and self._done is not None:
            await self._done(interaction)

    async def _on_cancel(self, interaction: discord.Interaction):
        self._used = True
        self.stop()
        await interaction.response.edit_message(content="Cancelled. Nothing was changed.", view=None)
