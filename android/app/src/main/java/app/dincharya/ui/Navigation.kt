package app.dincharya.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import app.dincharya.R

/** The five entries of the bar. Package A2 gives each its icon and its own graph of detail screens. */
enum class Place(val route: String, @param:StringRes val label: Int) {
    Today("today", R.string.today),
    Calendar("calendar", R.string.calendar),
    Assistant("assistant", R.string.assistant),
    Areas("areas", R.string.areas),
    Settings("settings", R.string.settings),
}

@Composable
fun App(nav: NavHostController = rememberNavController()) {
    val here by nav.currentBackStackEntryAsState()
    Scaffold(bottomBar = {
        NavigationBar {
            for (place in Place.entries) NavigationBarItem(
                selected = here?.destination?.route == place.route,
                onClick = { nav.open(place) },
                icon = {},
                label = { Text(stringResource(place.label)) },
            )
        }
    }) { space ->
        NavHost(nav, startDestination = Place.Today.route, Modifier.padding(space)) {
            for (place in Place.entries) composable(place.route) {
                Text(
                    stringResource(place.label),
                    Modifier.padding(16.dp).semantics { heading() },
                    style = MaterialTheme.typography.headlineLarge,
                )
            }
        }
    }
}

/** Each entry keeps its own place; back leads to Today and then out of the app. */
private fun NavHostController.open(place: Place) = navigate(place.route) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}
