from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

from database.queries import (
    get_active_user_ticket,
    get_ticket,
    is_banned,
    list_user_tickets,
    save_rating,
)
from keyboards.user import main_menu
from services.tickets import create_ticket

router = Router()

FAQ_TEXT = (
    "<b>Частые вопросы</b>\n\n"
    "<b>Как создать обращение?</b>\n"
    "Нажмите «Написать в поддержку» и отправьте сообщение: текст, фото или документ.\n\n"
    "<b>Сколько ждать ответа?</b>\n"
    "Обращение попадает к администраторам сразу. Как только его примут, вы получите уведомление.\n\n"
    "<b>Можно ли дописать в обращение?</b>\n"
    "Да, пока оно не закрыто, просто пишите сюда — сообщения уйдут специалисту."
)


class UserFlow(StatesGroup):
    waiting_ticket = State()


@router.callback_query(F.data == "new_ticket")
async def new_ticket(call: CallbackQuery, state: FSMContext):
    user_id = call.from_user.id

    if await is_banned(user_id):
        await call.answer("Доступ к поддержке ограничен.", show_alert=True)
        return

    active = await get_active_user_ticket(user_id)
    if active:
        await call.answer(
            f"У вас уже есть активное обращение №{active['id']}. "
            "Просто напишите сообщение в этот чат.",
            show_alert=True,
        )
        return

    await state.set_state(UserFlow.waiting_ticket)
    await call.answer()
    if call.message:
        await call.message.answer(
            "Опишите вашу проблему одним сообщением (текст, фото или документ).\n"
            "Для отмены: /cancel"
        )


@router.message(Command("cancel"), UserFlow.waiting_ticket)
async def cancel_ticket(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено.", reply_markup=main_menu())


@router.message(
    F.chat.type == "private",
    UserFlow.waiting_ticket,
    ~F.text.startswith("/"),
)
async def receive_ticket(message: Message, state: FSMContext):
    user_id = message.from_user.id

    if await is_banned(user_id):
        await state.clear()
        await message.answer("Доступ к поддержке ограничен.")
        return

    if not (message.text or message.caption or message.photo or message.document):
        await message.answer("Отправьте текст, фото или документ.")
        return

    # Защита от дублей: активное обращение могло появиться, пока шёл ввод.
    if await get_active_user_ticket(user_id):
        await state.clear()
        await message.answer("У вас уже есть активное обращение, пишите в него.")
        return

    ticket_id = await create_ticket(message)
    await state.clear()
    await message.answer(
        f"Обращение №{ticket_id} создано. Мы уведомим вас, когда его примут.\n"
        "Дополнительные сообщения можно писать сюда."
    )


@router.callback_query(F.data == "my_tickets")
async def my_tickets(call: CallbackQuery):
    tickets = await list_user_tickets(call.from_user.id)
    await call.answer()
    if not call.message:
        return
    if not tickets:
        await call.message.answer("У вас пока нет обращений.")
        return
    lines = ["<b>Мои обращения</b>"]
    for t in tickets:
        lines.append(f"№{t['id']} — {t['status_label']}")
    await call.message.answer("\n".join(lines))


@router.callback_query(F.data == "faq")
async def faq(call: CallbackQuery):
    await call.answer()
    if call.message:
        await call.message.answer(FAQ_TEXT)


@router.callback_query(F.data.startswith("rate:"))
async def rate(call: CallbackQuery):
    parts = (call.data or "").split(":")
    try:
        if len(parts) != 3:
            raise ValueError
        ticket_id, score = int(parts[1]), int(parts[2])
        if ticket_id <= 0 or not 1 <= score <= 5:
            raise ValueError
    except ValueError:
        await call.answer("Некорректная оценка.", show_alert=True)
        return

    ticket = await get_ticket(ticket_id)
    if (
        not ticket
        or ticket["user_id"] != call.from_user.id
        or ticket["status"] != "closed"
    ):
        await call.answer("Оценить это обращение нельзя.", show_alert=True)
        return

    await save_rating(ticket_id, call.from_user.id, score)
    await call.answer("Спасибо за оценку!")
    if call.message:
        try:
            await call.message.edit_text(
                f"Спасибо! Ваша оценка обращению №{ticket_id}: {score}/5"
            )
        except Exception:
            pass
