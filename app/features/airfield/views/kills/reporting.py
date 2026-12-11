"""Kill-report interaction flow: one popup with the aircraft, the count and (when there is a choice) the flight."""
import discord
from discord import ui

from app.libs.content.text import clip
from app.libs.discord.limits import MAX_OPTION_DESCRIPTION, MAX_OPTION_LABEL, MAX_SELECT_OPTIONS
from app.libs.discord.responses import Responder
from app.features.airfield.dashboard import refresh_kill_board
from app.features.airfield.repository import AirfieldRepository
from app.libs.modals import BaseModal
from app.libs.views.views import BaseView

MAX_KILLS_PER_REPORT = 5  # a Discord dropdown holds at most 25 options
PREVIOUS_FLIGHT = "previous"
CUSTOM_KILL = "custom"


class KillReportModal(BaseModal, title="Report Kills"):
    """
    With an active flight the kills are recorded against it. With only a finished flight the pilot chooses between
    that flight and a custom kill (no flight). With neither, it is a custom kill and the flight question is left out.
    """

    def __init__(self, kill_types, active_flight, previous_flight):
        super().__init__()
        self.kill_types = {t.key: t for t in kill_types}
        self.active_flight_id = active_flight["id"] if active_flight else None
        self.previous_flight_id = previous_flight["id"] if previous_flight else None

        self.aircraft = ui.Select(
            placeholder="Choose the aircraft you shot down...",
            options=[
                discord.SelectOption(
                    label=clip(t.label, MAX_OPTION_LABEL), value=t.key, description=clip(t.description, MAX_OPTION_DESCRIPTION)
                )
                for t in list(kill_types)[:MAX_SELECT_OPTIONS]
            ],
        )
        self.count = ui.Select(
            placeholder="How many?",
            options=[discord.SelectOption(label=str(n), default=(n == 1)) for n in range(1, MAX_KILLS_PER_REPORT + 1)],
        )

        note = f"Recorded against your active {active_flight['plane_type']} flight." if active_flight else None
        self.add_item(ui.Label(text="Aircraft shot down", description=note, component=self.aircraft))
        self.add_item(ui.Label(text="How many", component=self.count))

        self.flight = None
        if not active_flight and previous_flight:
            self.flight = ui.Select(options=[
                discord.SelectOption(
                    label=clip(f"Previous flight: {previous_flight['plane_type']} ({previous_flight['status']})", MAX_OPTION_LABEL),
                    value=PREVIOUS_FLIGHT, default=True,
                ),
                discord.SelectOption(label="Custom kill (no flight)", value=CUSTOM_KILL),
            ])
            self.add_item(ui.Label(text="Flight", component=self.flight))

    async def on_submit(self, interaction: discord.Interaction):
        kill_type = self.kill_types[self.aircraft.values[0]]
        count = int(self.count.values[0])

        flight_id = self.active_flight_id
        if flight_id is None and self.flight is not None and self.flight.values[0] == PREVIOUS_FLIGHT:
            flight_id = self.previous_flight_id

        try:
            report_id = AirfieldRepository.add_kill_report(str(interaction.user.id), {kill_type.key: count}, flight_id)
        except ValueError:
            await Responder(interaction).send("That flight is no longer available. Press **Report Kills** to try again.")
            return
        if report_id is None:
            await Responder(interaction).send("Nothing was recorded.")
            return
        await Responder(interaction).send(
            f"Recorded **{count}x {kill_type.label}**.",
            view=ReportAnotherView(), delete_after=60,
        )
        await refresh_kill_board(interaction.guild)


class ReportAnotherView(BaseView):
    def __init__(self):
        super().__init__(timeout=60)

    @ui.button(label="Report another aircraft", style=discord.ButtonStyle.secondary)
    async def another(self, interaction: discord.Interaction, button: ui.Button):
        await open_kill_report(interaction)


async def open_kill_report(interaction: discord.Interaction):
    """Opens the report popup, bound to the pilot's active flight or latest finished one where there is one."""
    kill_types = AirfieldRepository.get_kill_types()
    if not kill_types:
        await Responder(interaction).send("No kill types are configured.")
        return

    user_id = str(interaction.user.id)
    active_flight = AirfieldRepository.get_user_active_flight_in_war(user_id)
    previous_flight = None if active_flight else AirfieldRepository.get_user_latest_completed_flight(user_id)
    await interaction.response.send_modal(KillReportModal(kill_types, active_flight, previous_flight))
