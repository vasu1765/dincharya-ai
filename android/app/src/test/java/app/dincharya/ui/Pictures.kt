package app.dincharya.ui

import androidx.compose.ui.test.SemanticsNodeInteraction
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.captureRoboImage

/**
 * Compares the picture with src/test/screenshots/NAME.png; a difference or a missing picture fails the test.
 * `build.py record` writes them, `gallery.py` shows the present ones without touching the references.
 */
@OptIn(ExperimentalRoborazziApi::class)
fun SemanticsNodeInteraction.assertPicture(name: String) = captureRoboImage(
    "${System.getProperty("dincharya.screens")}/$name.png",
    RoborazziOptions(compareOptions = RoborazziOptions.CompareOptions(changeThreshold = 0f)),
)
