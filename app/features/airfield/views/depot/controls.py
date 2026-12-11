import discord
from discord import ui
from app.libs.discord.responses import Responder
from app.libs.views.views import BaseView
from app.features.airfield.permissions import can_use_airfield
from app.features.airfield.repository import AirfieldRepository
from app.features.airfield.views.depot.modals import CreateDepotModal, LossCauseModal
from app.features.airfield.views.depot.quick import open_add_stock, open_take_out
from app.features.airfield.views.depot.selects import DepotSelect, DestinationSelectView
from app.features.airfield.views.depot.flight import finish_flight

class FlightReturnStatusView(BaseView):
    """Logs how the flight ended. A returned Transport flight also asks which depot it delivered to."""
    def __init__(self, flight):
        super().__init__(timeout=180)
        self.airfield_id = flight["airfield_id"]
        self.is_transport = (flight["usecase"] or "").strip().lower() == "plane transfer"

    @ui.button(label="Returned", style=discord.ButtonStyle.green, emoji="🛬")
    async def returned(self, interaction: discord.Interaction, button: ui.Button):
        if self.is_transport:
            await Responder(interaction).send(
                "Transport flight: select the depot the aircraft was delivered to.",
                view=DestinationSelectView(self.airfield_id)
            )
        else:
            await finish_flight(interaction, "Returned")

    @ui.button(label="Loss", style=discord.ButtonStyle.danger, emoji="💥")
    async def loss(self, interaction: discord.Interaction, button: ui.Button):
        if not AirfieldRepository.get_user_active_flight(str(interaction.user.id)):
            await Responder(interaction).send("You don't have an active flight to log.")
            return
        await interaction.response.send_modal(LossCauseModal())


# Buttons that have nothing to work on until the active war has a depot.
NEEDS_A_DEPOT = frozenset({
    "scum:flight", "scum:add_stock", "scum:fix_stock", "scum:view_depots", "scum:delete_depot",
})


class DepotManagementView(BaseView):
    def __init__(self):
        super().__init__(timeout=None)
        # Built fresh every time the panel is refreshed, so the buttons follow the state of the war.
        if not AirfieldRepository.get_airfields():
            for item in self.children:
                if isinstance(item, ui.Button) and item.custom_id in NEEDS_A_DEPOT:
                    item.disabled = True

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if can_use_airfield(interaction.user):
            return True
        await Responder(interaction).send("You don't have permission to use these controls.")
        return False

    @ui.button(label="Take Out Aircraft", style=discord.ButtonStyle.green, custom_id="scum:flight", row=0)
    async def take_out(self, interaction: discord.Interaction, button: ui.Button):
        await open_take_out(interaction)

    @ui.button(label="Log Flight Outcome", style=discord.ButtonStyle.primary, custom_id="scum:return", row=0)
    async def log_return(self, interaction: discord.Interaction, button: ui.Button):
        active_flight = AirfieldRepository.get_user_active_flight(str(interaction.user.id))
        if not active_flight:
            await Responder(interaction).send("You don't have an active flight to log.")
            return
        await Responder(interaction).send(
            f"Logging your **{active_flight['plane_type']}** flight. Select how it ended:",
            view=FlightReturnStatusView(active_flight)
        )

    # Row 1: looking at and changing what is in the depots. Add Stock is green: it is used all the time.
    @ui.button(label="View Depots", style=discord.ButtonStyle.secondary, custom_id="scum:view_depots", row=1)
    async def view_depots(self, interaction: discord.Interaction, button: ui.Button):
        view = BaseView()
        view.add_item(DepotSelect("view_details"))
        await Responder(interaction).send("Select the depot to view:", view=view)

    @ui.button(label="Add Stock", style=discord.ButtonStyle.green, custom_id="scum:add_stock", row=1)
    async def add_stock(self, interaction: discord.Interaction, button: ui.Button):
        await open_add_stock(interaction)

    @ui.button(label="Fix Stock", style=discord.ButtonStyle.secondary, custom_id="scum:fix_stock", row=1)
    async def fix_stock(self, interaction: discord.Interaction, button: ui.Button):
        view = BaseView()
        view.add_item(DepotSelect("fix_stock"))
        await Responder(interaction).send("Select the depot whose aircraft stock you want to fix:", view=view)

    # Row 2: managing the depots themselves, with the destructive button last and away from the everyday ones.
    @ui.button(label="Create Depot", style=discord.ButtonStyle.secondary, custom_id="scum:create_depot", row=2)
    async def create_depot(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(CreateDepotModal())

    @ui.button(label="Delete Depot", style=discord.ButtonStyle.danger, custom_id="scum:delete_depot", row=2)
    async def delete_depot(self, interaction: discord.Interaction, button: ui.Button):
        view = BaseView()
        view.add_item(DepotSelect("delete"))
        await Responder(interaction).send("Select the depot to delete:", view=view)
