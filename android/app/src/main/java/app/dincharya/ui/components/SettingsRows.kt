package app.dincharya.ui.components

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** One block of Settings. */
@Composable
fun SettingsGroup(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.fillMaxWidth().padding(bottom = 8.dp)) {
        SectionTitle(title)
        content()
    }

/** One of several; counts at once, without Confirm. */
@Composable
fun ChoiceRows(options: List<String>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) =
    Column(modifier.fillMaxWidth().selectableGroup()) {
        options.forEachIndexed { index, option ->
            Row(
                Modifier.fillMaxWidth().selectable(index == selected, role = Role.RadioButton) { onSelect(index) }
                    .heightIn(min = 48.dp).padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                RadioButton(index == selected, null)
                Spacer(Modifier.width(14.dp))
                AppText(option)
            }
        }
    }

@Composable
fun SwitchRow(title: String, note: String?, on: Boolean, onChange: (Boolean) -> Unit, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth().toggleable(on, role = Role.Switch, onValueChange = onChange).heightIn(min = 48.dp).padding(16.dp, 10.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    TitleAndLines(title, listOfNotNull(note), Modifier.weight(1f))
    Spacer(Modifier.width(16.dp))
    Switch(on, null)
}

/** Something that happens on a press, such as "Delete saved data". Ask first where something is lost. */
@Composable
fun ActionRow(title: String, note: String?, onClick: () -> Unit, modifier: Modifier = Modifier) = Column(
    modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 48.dp).padding(16.dp, 10.dp)
        .semantics(mergeDescendants = true) {},
) { TitleAndLines(title, listOfNotNull(note)) }

/** The name of a setting above its [ChoiceRows]. */
@Composable
fun SettingTitle(text: String, modifier: Modifier = Modifier) =
    AppText(text, modifier.padding(start = 16.dp, top = 6.dp, end = 16.dp), MaterialTheme.typography.titleMedium)
