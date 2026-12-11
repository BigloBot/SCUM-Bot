"""One-popup versions of the two most used airfield actions: taking an aircraft out and submitting planes."""
import discord
from discord import ui

from app.features.airfield.repository import STOCK_SOURCES, AirfieldRepository
from app.features.airfield.views.depot.embeds import summarize_stock
from app.features.airfield.views.depot.flight import MISSION_PRESETS, checkout_and_log
from app.features.airfield.views.depot.modals import add_stock, log_stock_added, stock_added_text
from app.libs.content.text import clip
from app.libs.discord.limits import MAX_OPTION_DESCRIPTION, MAX_OPTION_LABEL, MAX_SELECT_OPTIONS
from app.libs.discord.responses import Responder
from app.libs.modals import BaseModal

MAX_STOCK_QUANTITY = 5  # the most aircraft one Submit Plane popup can add
MAX_MISSION_LENGTH = 200
OTHER_MISSION = "Other"


def depot_options(*, show_stock: bool) -> list[discord.SelectOption]:
    """One option per active depot, with its location and (optionally) how many aircraft it holds."""
    planes = AirfieldRepository.get_aircraft_types()
    options = []
    for depot in AirfieldRepository.get_airfields()[:MAX_SELECT_OPTIONS]:
        text = f"Location: {depot['location']}"
        if show_stock:
            held = sum(n for _, n in summarize_stock(AirfieldRepository.get_stock_summary(depot["id"]), planes))
            text += f" · {held} aircraft in stock"
        options.append(discord.SelectOption(
            label=clip(depot["name"], MAX_OPTION_LABEL),
            value=str(depot["id"]),
            description=clip(text, MAX_OPTION_DESCRIPTION),
        ))
    return options


def aircraft_type_options(*, show_stock: bool) -> list[discord.SelectOption]:
    """One option per configured aircraft. The stock shown is the total across every active depot."""
    planes = AirfieldRepository.get_aircraft_types()
    totals = dict(summarize_stock(AirfieldRepository.get_total_stock(), planes)) if show_stock else {}
    options = []
    for plane in planes[:MAX_SELECT_OPTIONS]:
        text = plane.description
        if show_stock:
            text += f" · {totals.get(plane.label, 0)} in stock (all depots)"
        options.append(discord.SelectOption(
            label=clip(plane.label, MAX_OPTION_LABEL),
            value=plane.label,
            description=clip(text, MAX_OPTION_DESCRIPTION),
        ))
    return options


async def _can_open(interaction: discord.Interaction) -> bool:
    """The popup needs a depot and an aircraft type to choose from; say so instead of opening an empty one."""
    if not AirfieldRepository.get_airfields():
        await Responder(interaction).send("There are no depots in the active war yet. Create one first.")
        return False
    if not AirfieldRepository.get_aircraft_types():
        await Responder(interaction).send("No aircraft types are configured.")
        return False
    return True


async def open_take_out(interaction: discord.Interaction):
    if not await _can_open(interaction):
        return
    # Checked before the popup so a pilot doesn't fill in a form that can't be accepted.
    if AirfieldRepository.get_user_active_flight(str(interaction.user.id)):
        await Responder(interaction).send(
            "You already have an active flight. Press **Log Flight Outcome** to finish it first."
        )
        return
    await interaction.response.send_modal(TakeOutModal())


async def open_add_stock(interaction: discord.Interaction):
    if not await _can_open(interaction):
        return
    await interaction.response.send_modal(AddStockModal())


class TakeOutModal(BaseModal, title="Take Out Aircraft"):
    """Depot, aircraft and mission in one popup. Choosing Other asks for the mission in the text box below."""

    def __init__(self):
        super().__init__()
        self.depot = ui.Select(placeholder="Choose a depot...", options=depot_options(show_stock=True))
        self.aircraft = ui.Select(placeholder="Choose an aircraft...", options=aircraft_type_options(show_stock=True))
        self.mission = ui.Select(
            placeholder="Choose a mission...", options=[discord.SelectOption(label=m) for m in MISSION_PRESETS])
        self.details = ui.TextInput(
            placeholder="Describe the operation", required=False,
            style=discord.TextStyle.paragraph, max_length=MAX_MISSION_LENGTH,
        )
        self.add_item(ui.Label(text="Depot", component=self.depot))
        self.add_item(ui.Label(text="Aircraft", component=self.aircraft))
        self.add_item(ui.Label(text="Mission", component=self.mission))
        self.add_item(ui.Label(
            text="Mission details", description="Only needed when the mission is Other.", component=self.details))

    async def on_submit(self, interaction: discord.Interaction):
        airfield_id = int(self.depot.values[0])
        plane_type = self.aircraft.values[0]
        mission = self.mission.values[0]
        if mission == OTHER_MISSION:
            mission = self.details.value.strip()
            if not mission:
                await Responder(interaction).send(
                    "You chose the **Other** mission but didn't describe it. Press **Take Out Aircraft** to try again."
                )
                return
        await checkout_and_log(interaction, airfield_id, plane_type, mission)


class AddStockModal(BaseModal, title="Submit Plane"):
    """Depot, aircraft, where it came from and how many, in one popup."""

    def __init__(self):
        super().__init__()
        self.depot = ui.Select(placeholder="Choose a depot...", options=depot_options(show_stock=False))
        self.aircraft = ui.Select(placeholder="Choose an aircraft...", options=aircraft_type_options(show_stock=False))
        self.source = ui.Select(
            placeholder="How was it acquired?", options=[discord.SelectOption(label=s) for s in STOCK_SOURCES])
        self.quantity = ui.Select(
            placeholder="How many?",
            options=[
                discord.SelectOption(label=str(n), default=(n == 1)) for n in range(1, MAX_STOCK_QUANTITY + 1)
            ],
        )
        self.add_item(ui.Label(text="Depot", component=self.depot))
        self.add_item(ui.Label(text="Aircraft", component=self.aircraft))
        self.add_item(ui.Label(
            text="Source", description="Produced, purchased or other.", component=self.source))
        self.add_item(ui.Label(text="Quantity", component=self.quantity))

    async def on_submit(self, interaction: discord.Interaction):
        airfield_id = int(self.depot.values[0])
        plane_type = self.aircraft.values[0]
        source = self.source.values[0]
        quantity = int(self.quantity.values[0])

        if not add_stock(airfield_id, plane_type, str(interaction.user.id), source, quantity):
            await Responder(interaction).send("That depot is no longer active in the current war.")
            return
        depot = AirfieldRepository.get_depot_by_id(airfield_id)
        where = f" at **{depot['name']}**" if depot else ""
        await Responder(interaction).send(
            f"Added {stock_added_text(plane_type, source, quantity)} to the stockpile{where}."
        )
        await log_stock_added(interaction, airfield_id, plane_type, source, quantity)
