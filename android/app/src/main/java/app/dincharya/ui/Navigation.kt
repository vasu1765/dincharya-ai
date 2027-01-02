package app.dincharya.ui

import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraphBuilder
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import app.dincharya.R
import app.dincharya.ui.change.Setting
import app.dincharya.ui.components.AppScaffold
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.YearMonth

/** The five entries of the bar. */
enum class Place(val route: String, @param:StringRes val label: Int, @param:DrawableRes val icon: Int) {
    Today("today", R.string.today, R.drawable.today),
    Calendar("calendar", R.string.calendar, R.drawable.calendar_month),
    Assistant("assistant", R.string.assistant, R.drawable.chat_bubble),
    Areas("areas", R.string.areas, R.drawable.category),
    Settings("settings", R.string.settings, R.drawable.settings),
}

enum class CalendarView { Day, Week, Month }

/** The addresses of all screens: DESIGN section 2. The API sends the same words in `link` of an answer. */
object Routes {
    const val TODAY = "today"
    const val CALENDAR = "calendar"
    const val SCHEDULES = "calendar/schedules"
    const val AREAS = "areas"
    const val LEARNING = "area/learning"
    const val ROUTINES = "area/routines"
    const val BILLS = "area/bills"
    const val REFLECTION = "area/reflection"
    const val SETTINGS = "settings"
    const val CONNECTION = "settings/connection"
    const val STATUS = "settings/status"
    const val PHONE_REMINDERS = "settings/reminders"
    const val NEW_SCHEDULE = "schedule/new"

    fun day(date: LocalDate) = "calendar/day/$date"
    fun week(date: LocalDate) = "calendar/week/$date"
    fun month(month: YearMonth) = "calendar/month/$month"
    fun calendar(view: CalendarView, date: LocalDate) = when (view) {
        CalendarView.Day -> day(date)
        CalendarView.Week -> week(date)
        CalendarView.Month -> month(YearMonth.from(date))
    }
    /** [starts]: the date of it that was opened, which then can be moved or skipped. */
    fun schedule(id: String, starts: OffsetDateTime? = null) = "schedule/${Uri.encode(id)}" + (starts?.let { "?starts=${Uri.encode("$it")}" } ?: "")
    fun changeSchedule(id: String) = "schedule/${Uri.encode(id)}/change"
    fun newSchedule(date: LocalDate? = null) = NEW_SCHEDULE + (date?.let { "?date=$it" } ?: "")
    fun setting(name: String) = "settings/edit/$name"
    fun goal(id: String) = "$LEARNING/${Uri.encode(id)}"
    fun routine(id: String) = "$ROUTINES/${Uri.encode(id)}"

    /** Fills the field of the Assistant and sends nothing. */
    fun assistant(text: String) = "assistant?text=${Uri.encode(text)}"

    private val fixed = setOf(SCHEDULES, LEARNING, ROUTINES, BILLS, REFLECTION, CONNECTION, STATUS, PHONE_REMINDERS, NEW_SCHEDULE)

    /** True for an address that [Navigator.open] can show. A link from a newer API may be unknown here. */
    fun isKnown(route: String): Boolean {
        if (route in fixed || rootOf(route) != null) return true
        if (route.startsWith("$NEW_SCHEDULE?date=")) return runCatching { LocalDate.parse(route.substringAfter('=')) }.isSuccess
        if (route.startsWith("schedule/") && "?starts=" in route) {
            return runCatching { OffsetDateTime.parse(Uri.decode(route.substringAfter("?starts="))) }.isSuccess && isKnown(route.substringBefore('?'))
        }
        if (route.startsWith("schedule/") && route.endsWith("/change")) return isKnown(route.removeSuffix("/change"))
        val last = route.substringAfterLast('/', "")
        return last.isNotEmpty() && when (route.substringBeforeLast('/')) {
            "calendar/day", "calendar/week" -> runCatching { LocalDate.parse(last) }.isSuccess
            "calendar/month" -> runCatching { YearMonth.parse(last) }.isSuccess
            "settings/edit" -> Setting.of(last) != null
            "schedule", LEARNING, ROUTINES -> '?' !in last && '#' !in last
            else -> false
        }
    }

    internal fun rootOf(route: String): Place? = Place.entries.find { it.route == route }
        ?: Place.Assistant.takeIf { route.startsWith("assistant?text=") }
}

/** What a screen may do with the navigation. */
interface Navigator {
    /**
     * Opens a screen on top of the present one in the same entry of the bar; Back returns here.
     * The first screen of an entry (`settings`, `areas`, `assistant?text=…`) changes to that entry instead.
     * An unknown address does nothing and gives false.
     */
    fun open(route: String): Boolean

    /** The same place with other content: another day, or Week instead of Month. Back does not return here. */
    fun replace(route: String)

    fun back()
}

/** One controller for each entry, so each keeps its own screens and scroll positions. */
private class AppNavigator(
    private val controllers: Map<Place, NavHostController>,
    private val place: MutableState<Place>,
    private val waiting: MutableState<String?>,
) : Navigator {
    private val here get() = controllers.getValue(place.value)

    /** Pressing an entry shows where it was left; pressing it again goes to its first screen. */
    fun press(entry: Place) { if (entry == place.value) reset(entry.route) else place.value = entry }

    override fun open(route: String): Boolean {
        if (!Routes.isKnown(route)) return false
        when (val root = Routes.rootOf(route)) {
            null -> here.navigate(route)
            place.value -> reset(route)
            else -> { waiting.value = route; place.value = root }     // its graph exists only once it is on the screen
        }
        return true
    }

    override fun replace(route: String) {
        val now = here.currentDestination ?: return
        here.navigate(route) { popUpTo(now.id) { inclusive = true } }
    }

    override fun back() {
        if (here.previousBackStackEntry != null) here.popBackStack() else place.value = Place.Today
    }

    fun reset(route: String) = here.navigate(route) { popUpTo(here.graph.id) { inclusive = true } }
}

/** The whole app: the bar and the screen of the present entry. */
@Composable
fun App(screens: Screens = Screens()) {
    val controllers = Place.entries.associateWith { key(it) { rememberNavController() } }
    val place = rememberSaveable { mutableStateOf(Place.Today) }
    val waiting = rememberSaveable { mutableStateOf<String?>(null) }
    val navigator = remember { AppNavigator(controllers, place, waiting) }
    val kept = rememberSaveableStateHolder()
    AppScaffold(place.value, navigator::press) {
        // Below the NavHost, which takes Back first while it has a screen to go up to. On Today, Back leaves the app.
        BackHandler(place.value != Place.Today) { place.value = Place.Today }
        kept.SaveableStateProvider(place.value.name) {
            val controller = controllers.getValue(place.value)
            NavHost(controller, startDestination = place.value.start) { screens(screens, navigator) }
            LaunchedEffect(waiting.value) {
                waiting.value?.let { navigator.reset(it) }
                waiting.value = null
            }
        }
    }
}

private val Place.start get() = if (this == Place.Assistant) ASSISTANT else route
private const val ASSISTANT = "assistant?text={text}"

/** Every entry knows every screen: a schedule opened from Today stays in Today. */
private fun NavGraphBuilder.screens(screens: Screens, nav: Navigator) {
    composable(Routes.TODAY) { screens.today(nav) }
    composable(Routes.CALENDAR) { screens.calendar(nav, CalendarView.Month, null) }
    composable("calendar/day/{date}") { screens.calendar(nav, CalendarView.Day, LocalDate.parse(it.text("date"))) }
    composable("calendar/week/{date}") { screens.calendar(nav, CalendarView.Week, LocalDate.parse(it.text("date"))) }
    composable("calendar/month/{month}") {
        screens.calendar(nav, CalendarView.Month, YearMonth.parse(it.text("month")).atDay(1))
    }
    composable(Routes.SCHEDULES) { screens.schedules(nav) }
    composable("schedule/{id}?starts={starts}", listOf(optional("starts"))) {
        screens.schedule(nav, it.text("id"), it.arguments?.getString("starts")?.let(OffsetDateTime::parse))
    }
    composable("${Routes.NEW_SCHEDULE}?date={date}", listOf(optional("date"))) { screens.form(nav, null, it.arguments?.getString("date")?.let(LocalDate::parse)) }
    composable("schedule/{id}/change") { screens.form(nav, it.text("id"), null) }
    composable(ASSISTANT, listOf(optional("text"))) {
        screens.assistant(nav, it.arguments?.getString("text"))
    }
    composable(Routes.AREAS) { screens.areas(nav) }
    composable(Routes.LEARNING) { screens.learning(nav) }
    composable("area/learning/{id}") { screens.goal(nav, it.text("id")) }
    composable(Routes.ROUTINES) { screens.routines(nav) }
    composable("area/routines/{id}") { screens.routine(nav, it.text("id")) }
    composable(Routes.BILLS) { screens.bills(nav) }
    composable(Routes.REFLECTION) { screens.reflection(nav) }
    composable(Routes.SETTINGS) { screens.settings(nav) }
    composable(Routes.CONNECTION) { screens.connection(nav) }
    composable(Routes.STATUS) { screens.status(nav) }
    composable(Routes.PHONE_REMINDERS) { screens.reminders(nav) }
    composable("settings/edit/{name}") { screens.setting(nav, it.text("name")) }
}

private fun optional(name: String) = navArgument(name) { type = NavType.StringType; nullable = true }
private fun NavBackStackEntry.text(name: String) = checkNotNull(arguments?.getString(name))
