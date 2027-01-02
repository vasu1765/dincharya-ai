package app.dincharya.ui.bills

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.dincharya.R
import app.dincharya.data.AppData
import app.dincharya.data.BillDue
import app.dincharya.data.Bills
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.ui.Navigator
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.Scrolling
import app.dincharya.ui.areas.asOf
import app.dincharya.ui.areas.hidingAmounts
import app.dincharya.ui.areas.noOpenBill
import app.dincharya.ui.areas.savedAsOf
import app.dincharya.ui.components.AppText
import app.dincharya.ui.components.DueRow
import app.dincharya.ui.components.EmptyText
import app.dincharya.ui.components.LoadingLines
import app.dincharya.ui.components.PaidRow
import app.dincharya.ui.components.Part
import app.dincharya.ui.components.PartOff
import app.dincharya.ui.components.PartTopBar
import app.dincharya.ui.components.Screen
import app.dincharya.ui.components.SectionTitle
import app.dincharya.ui.components.TelegramHint
import app.dincharya.ui.components.YearRow
import app.dincharya.ui.components.rememberNow
import app.dincharya.ui.inIndia
import app.dincharya.ui.loaded
import app.dincharya.ui.screenState
import java.time.LocalDate

private const val FIRST_YEAR = 2000          // the API knows no earlier one

/** What is open, what comes within 31 days, and what was paid in a year. */
@Composable
fun BillsScreen(data: AppData, nav: Navigator) {
    val answer by loaded(data) { data.repository.bills() }
    var chosen by rememberSaveable { mutableStateOf<Int?>(null) }          // null: this year
    val ofYear = chosen?.let { year -> loaded(data, year) { data.repository.bills(year) }.value } ?: answer
    val showAmounts by data.choices.showAmounts.collectAsStateWithLifecycle()
    val today = rememberNow(data.clock).toLocalDate()
    Screen(
        { PartTopBar(stringResource(R.string.bills), part = Part.Bills, off = answer.data?.enabled == false, onBack = nav::back) },
        answer.screenState(), today, data.repository::refresh, { nav.open(Routes.CONNECTION) },
    ) { bills ->
        val saved = answer.savedAsOf()
        Scrolling {
            if (!bills.enabled) PartOff(Part.Bills)
            else {
                if (bills.open.isEmpty() && bills.coming.isEmpty() && bills.paid?.items.isNullOrEmpty())
                    EmptyText(stringResource(R.string.bills_none), example = "Track the electricity bill")
                else {
                    Dues(stringResource(R.string.bills_open).asOf(saved, today), bills.open, noOpenBill(saved), today, !showAmounts)
                    Dues(stringResource(R.string.bills_coming), bills.coming, R.string.bills_nothing_coming, today, !showAmounts)
                }
                val last = bills.paid?.year ?: today.year
                val year = chosen ?: last
                YearRow(
                    stringResource(R.string.bills_paid_in, year).asOf(ofYear.savedAsOf(), today),
                    onBefore = if (year > FIRST_YEAR) ({ chosen = year - 1 }) else null,
                    onAfter = if (year < last) ({ chosen = (year + 1).takeIf { it < last } }) else null,
                )
                Paid(ofYear, year, !showAmounts)
                TelegramHint(stringResource(R.string.bills_note))
            }
        }
    }
}

@Composable
private fun Dues(title: String, bills: List<BillDue>, @StringRes none: Int, today: LocalDate, hidden: Boolean) {
    SectionTitle(title)
    if (bills.isEmpty()) Sentence(stringResource(none))
    for (bill in bills) DueRow(bill.name.hidingAmounts(hidden), bill.due.inIndia().toLocalDate(), today)
}

@Composable
private fun Paid(answer: Loaded<Bills>, year: Int, hidden: Boolean) {
    val paid = answer.data?.paid
    when {
        paid == null && answer.problem == null -> LoadingLines()
        paid == null -> Sentence(stringResource(if (answer.problem == Problem.NotReachable) R.string.areas_not_read else R.string.unreadable))
        paid.items.isEmpty() -> Sentence(stringResource(R.string.bills_no_payments, year))
        // the key: an amount that a tap has shown is not shown for another bill or year
        else -> for (bill in paid.items) key(year, bill.billId) { PaidRow(bill.name.hidingAmounts(hidden), bill.payments, bill.amountPaise, hidden) }
    }
}

@Composable
private fun Sentence(text: String) = AppText(text, Modifier.padding(16.dp, 4.dp))
