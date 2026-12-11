import discord
from discord import ui
from app.libs.discord.responses import Responder
from app.libs.views.confirm import ConfirmView
from app.libs.views.forms import FormError
from app.libs.content.text import clip
from app.libs.discord.limits import MAX_OPTION_DESCRIPTION, MAX_OPTION_LABEL, MAX_SELECT_OPTIONS
from app.libs.views.views import BaseView, FacilitySelect
from app.features.airfield.repository import AirfieldRepository
from app.libs.discord.threads import update_thread_state, send_thread_message
from app.features.airfield.views.depot.flight import finish_flight
from app.features.airfield.dashboard import refresh_controls
from app.features.airfield.views.depot.modals import FixStockCountModal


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

        super().__init__(placeholder="Choose an aircraft...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "NONE":
            await Responder(interaction).send("No aircraft types are configured.")
            return
        await self.on_pick(interaction, self.values[0])

    async def on_pick(self, interaction: discord.Interaction, plane_type: str):
        raise NotImplementedError


class FixStockAircraftSelect(AircraftSelect):
    async def on_pick(self, interaction: discord.Interaction, plane_type: str):
        current_count = _aircraft_stock_count(
            AirfieldRepository.get_stock_summary(self.airfield_id), plane_type
        )
        await interaction.response.send_modal(
            FixStockCountModal(self.airfield_id, plane_type, current_count)
        )


class FixStockAircraftView(BaseView):
    def __init__(self, airfield_id: int):
        super().__init__(timeout=180)
        self.add_item(FixStockAircraftSelect(airfield_id))


async def confirm_delete_depot(interaction: discord.Interaction, airfield_id: int):
    """Asks before deleting a depot; the delete itself happens only when the person confirms."""
    depot = AirfieldRepository.get_depot_by_id(airfield_id)
    if not depot or depot["status"] != "ACTIVE":
        await Responder(interaction).send("That depot no longer exists.")
        return

    held = sum(row["count"] for row in AirfieldRepository.get_stock_summary(airfield_id))
    holds = f" It currently holds **{held}** aircraft." if held else ""

    async def delete(confirm_interaction: discord.Interaction) -> str:
        current = AirfieldRepository.get_depot_by_id(airfield_id)
        if not current or current["status"] != "ACTIVE":
            raise FormError("That depot was already deleted.")
        AirfieldRepository.delete_airfield(airfield_id)
        return f"Depot **{depot['name']}** deleted. Its thread has been locked and archived."

    async def done(confirm_interaction: discord.Interaction):
        if depot["thread_id"]:
            await send_thread_message(
                confirm_interaction.guild, depot["thread_id"],
                f"🗑️ {confirm_interaction.user.mention} has deleted this depot. This thread is now locked."
            )
            await update_thread_state(confirm_interaction.guild, depot["thread_id"], False, "Depot deleted")
        await refresh_controls(confirm_interaction.guild)

    await Responder(interaction).send(
        f"Delete depot **{depot['name']}** ({depot['location']})?{holds}\n"
        "Its thread will be locked and archived and it will leave the panel. Its history is kept for reports.",
        view=ConfirmView(delete, confirm_label="Delete depot", done=done),
    )


class DepotSelect(FacilitySelect):
    def __init__(self, action: str):
        self.action = action
        super().__init__(
            AirfieldRepository.get_airfields(),
            placeholder="Choose a depot...",
            empty_label="No depots available",
            empty_message="There are no depots in the active war yet.",
        )

    async def on_pick(self, interaction: discord.Interaction, airfield_id: int):
        if self.action == "fix_stock":
            if not AirfieldRepository.get_aircraft_types():
                await Responder(interaction).send("No aircraft types are configured.")
                return
            await Responder(interaction).send(
                "Select the aircraft whose stock count you want to fix:",
                view=FixStockAircraftView(airfield_id),
            )
        elif self.action == "view_details":
            depot = AirfieldRepository.get_depot_by_id(airfield_id)
            stock = AirfieldRepository.get_stock_summary(airfield_id)
            stock_str = "\n".join([f"• **{s['plane_type']}**: {s['count']}" for s in stock]) or "No aircraft registered in stock."
            await Responder(interaction).send(
                f"**{depot['name']}**\n"
                f"Location: **{depot['location']}**\n\n"
                f"**Stock Inventory:**\n{stock_str}"
            )
        elif self.action == "delete":
            await confirm_delete_depot(interaction, airfield_id)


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
            await Responder(interaction).send("There are no depots in the active war yet.")
            return
        await finish_flight(interaction, "Returned", int(self.values[0]))


class DestinationSelectView(BaseView):
    def __init__(self, source_airfield_id: int):
        super().__init__(timeout=180)
        self.add_item(DestinationSelect(source_airfield_id))
