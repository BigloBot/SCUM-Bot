import discord
from discord import ui
from app.libs.discord.responses import Responder
from app.libs.views.forms import FormAction, FormError, FormField, FormView, simple_options
from app.libs.content.text import clip
from app.libs.discord.limits import MAX_OPTION_DESCRIPTION, MAX_OPTION_LABEL, MAX_SELECT_OPTIONS
from app.libs.views.views import BaseView, FacilitySelect
from app.features.airfield.repository import STOCK_SOURCES, AirfieldRepository
from app.libs.discord.threads import update_thread_state, send_thread_message
from app.features.airfield.views.depot.flight import MISSION_PRESETS, checkout_and_log, finish_flight
from app.features.airfield.dashboard import refresh_controls
from app.features.airfield.views.depot.modals import (
    CustomMissionModal,
    FixStockCountModal,
    add_stock,
    log_stock_added,
    stock_added_text,
)

MAX_STOCK_QUANTITY = 5  # the most aircraft one Add Stock submission can add
STOCK_FORM_SECONDS = 300  # longer than the usual 30s reply: people take a moment to fill in three dropdowns


class MissionSelect(ui.Select):
    def __init__(self, airfield_id: int, plane_type: str):
        self.airfield_id = airfield_id
        self.plane_type = plane_type

        options = [discord.SelectOption(label=m) for m in MISSION_PRESETS]
        super().__init__(placeholder="Select mission / operation type...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        mission = self.values[0]
        if mission == "Other":
            await interaction.response.send_modal(CustomMissionModal(self.airfield_id, self.plane_type))
        else:
            await checkout_and_log(interaction, self.airfield_id, self.plane_type, mission)


class MissionSelectView(BaseView):
    def __init__(self, airfield_id: int, plane_type: str):
        super().__init__(timeout=180)
        self.add_item(MissionSelect(airfield_id, plane_type))


def aircraft_options(airfield_id: int) -> list[discord.SelectOption]:
    """One option per configured aircraft, each showing how many are in this depot's stockpile."""
    stock = AirfieldRepository.get_stock_summary(airfield_id)

    options = []
    for aircraft in AirfieldRepository.get_aircraft_types():
        count = _aircraft_stock_count(stock, aircraft.label)
        stock_text = f"{count} in stockpile" if count > 0 else "None registered in stockpile"
        options.append(discord.SelectOption(
            label=aircraft.label,
            value=aircraft.label,
            description=clip(f"{aircraft.description} · {stock_text}", MAX_OPTION_DESCRIPTION),
        ))
    return options


def _aircraft_stock_count(stock: list, plane_type: str) -> int:
    """Include older aircraft labels that stored a role in parentheses."""
    return sum(
        row["count"] for row in stock
        if row["plane_type"] == plane_type or row["plane_type"].startswith(f"{plane_type} (")
    )


class AircraftSelect(ui.Select):
    def __init__(self, airfield_id: int):
        self.airfield_id = airfield_id

        options = aircraft_options(airfield_id)
        if not options:
            options = [discord.SelectOption(label="No aircraft configured", value="NONE")]

        super().__init__(placeholder="Choose an aircraft type...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "NONE":
            await Responder(interaction).send("No aircraft types are configured.")
            return
        await self.on_pick(interaction, self.values[0])

    async def on_pick(self, interaction: discord.Interaction, plane_type: str):
        raise NotImplementedError


class CheckoutAircraftSelect(AircraftSelect):
    async def on_pick(self, interaction: discord.Interaction, plane_type: str):
        view = MissionSelectView(self.airfield_id, plane_type)
        await Responder(interaction).send(f"Select the mission for **{plane_type}**:", view=view)


class FixStockAircraftSelect(AircraftSelect):
    async def on_pick(self, interaction: discord.Interaction, plane_type: str):
        current_count = _aircraft_stock_count(
            AirfieldRepository.get_stock_summary(self.airfield_id), plane_type
        )
        await interaction.response.send_modal(
            FixStockCountModal(self.airfield_id, plane_type, current_count)
        )


class PlaneSelectView(BaseView):
    def __init__(self, airfield_id: int):
        super().__init__(timeout=180)
        self.add_item(CheckoutAircraftSelect(airfield_id))


class FixStockAircraftView(BaseView):
    def __init__(self, airfield_id: int):
        super().__init__(timeout=180)
        self.add_item(FixStockAircraftSelect(airfield_id))


def build_stock_form(airfield_id: int) -> FormView:
    """Adding stock in one message: aircraft, source and quantity dropdowns, then Add Stock to save."""

    async def submit(interaction: discord.Interaction, values: dict) -> str:
        if not add_stock(airfield_id, values["plane_type"], str(interaction.user.id), values["source"], values["quantity"]):
            raise FormError("That depot is no longer active in the current war.")
        return f"Added {stock_added_text(values['plane_type'], values['source'], values['quantity'])} to the stockpile."

    async def done(interaction: discord.Interaction, values: dict):
        await log_stock_added(interaction, airfield_id, values["plane_type"], values["source"], values["quantity"])

    return FormView(
        [
            FormField("plane_type", "an aircraft", "Choose an aircraft type...", aircraft_options(airfield_id)),
            FormField("source", "where the stock is from (produced, purchased or other)",
                      "How was it acquired?", simple_options(STOCK_SOURCES)),
            FormField("quantity", "a quantity", "How many?", simple_options(range(1, MAX_STOCK_QUANTITY + 1)),
                      default="1", convert=int),
        ],
        submit=submit,
        submit_label="Add Stock",
        submit_emoji="📦",
        done=done,
        timeout=STOCK_FORM_SECONDS,
    )


class DepotSelect(FacilitySelect):
    def __init__(self, action: str):
        self.action = action
        super().__init__(
            AirfieldRepository.get_airfields(),
            placeholder="Choose an airfield depot...",
            empty_label="No depots available",
            empty_message="There are no depots available.",
        )

    async def on_pick(self, interaction: discord.Interaction, airfield_id: int):
        if self.action == "add_stock":
            if not AirfieldRepository.get_aircraft_types():
                await Responder(interaction).send("No aircraft types are configured.")
                return
            await Responder(interaction).send(
                "Add aircraft stock - choose the aircraft, where it is from and how many, then press Add Stock:",
                view=build_stock_form(airfield_id),
                delete_after=STOCK_FORM_SECONDS
            )
        elif self.action == "fix_stock":
            if not AirfieldRepository.get_aircraft_types():
                await Responder(interaction).send("No aircraft types are configured.")
                return
            await Responder(interaction).send(
                "Select the aircraft type whose stock count you want to fix:",
                view=FixStockAircraftView(airfield_id),
            )
        elif self.action == "view_details":
            depot = AirfieldRepository.get_depot_by_id(airfield_id)
            stock = AirfieldRepository.get_stock_summary(airfield_id)
            stock_str = "\n".join([f"• **{s['plane_type']}**: {s['count']}" for s in stock]) or "No planes registered in stock."
            await Responder(interaction).send(
                f"**{depot['name']}**\n"
                f"Location: **{depot['location']}**\n\n"
                f"**Stock Inventory:**\n{stock_str}"
            )
        elif self.action == "delete":
            depot = AirfieldRepository.get_depot_by_id(airfield_id)
            AirfieldRepository.delete_airfield(airfield_id)
            await Responder(interaction).send("Depot deleted. Its thread has been locked and archived.")
            if depot and depot["thread_id"]:
                await send_thread_message(
                    interaction.guild, depot["thread_id"],
                    f"🗑️ {interaction.user.mention} has deleted this depot. This thread is now locked."
                )
                await update_thread_state(interaction.guild, depot["thread_id"], False, "Depot deleted")
            await refresh_controls(interaction.guild)
        elif self.action == "flight":
            view = PlaneSelectView(airfield_id)
            await Responder(interaction).send("Select the aircraft type you are taking out:", view=view)


class DestinationSelect(ui.Select):
    """For a returned Transport flight: the depot the aircraft was delivered to."""
    def __init__(self, source_airfield_id: int):
        depots = AirfieldRepository.get_airfields()
        options = [
            discord.SelectOption(
                label=clip(d["name"], MAX_OPTION_LABEL), value=str(d["id"]),
                description=clip(
                    ("Departed from here - " if d["id"] == source_airfield_id else "") + f"Location: {d['location']}",
                    MAX_OPTION_DESCRIPTION,
                ),
            )
            for d in depots[:MAX_SELECT_OPTIONS]
        ]
        if not options:
            options = [discord.SelectOption(label="No depots available", value="NONE")]
        super().__init__(placeholder="Choose the destination depot...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "NONE":
            await Responder(interaction).send("There are no depots available.")
            return
        await finish_flight(interaction, "Returned", int(self.values[0]))


class DestinationSelectView(BaseView):
    def __init__(self, source_airfield_id: int):
        super().__init__(timeout=180)
        self.add_item(DestinationSelect(source_airfield_id))



