package app.dincharya.ui.learning

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import app.dincharya.data.FakeRepository
import app.dincharya.data.Goal
import app.dincharya.data.GoalState
import app.dincharya.data.Learning
import app.dincharya.data.Loaded
import app.dincharya.data.Problem
import app.dincharya.data.Repository
import app.dincharya.data.Topic
import app.dincharya.data.TopicState
import app.dincharya.ui.Routes
import app.dincharya.ui.areas.ScreenTest
import kotlinx.coroutines.flow.flowOf
import org.junit.Assert.assertEquals
import org.junit.Test

private const val ALGEBRA = "5b0e6c1e-0000-4000-8000-000000000041"

class LearningTest : ScreenTest() {
    @Test
    fun `what is due, one goal open, the others folded`() {
        show { LearningScreen(data(), way) }
        fact("Sets", "Algebra · since 6 Feb")
        fact("Matrices", "Algebra · today")
        fact("Algebra", "1 of 6 topics done")
        fact("Algebra", "by 30 June 2027")
        fact("Next session", "Today, 6:00 PM")
        fact("Next topic", "Matrices")
        fact("Sets", "done · quiz 9 of 10 · revise 6 Feb")
        fact("संस्कृत", "No topics yet")
        fact("Databases", "4 of 4 topics done · completed")
        silent("Vector spaces")                                          // the sixth topic is behind "All 6 topics"
        press("All 6 topics")
        press("Databases")
        assertEquals(listOf(Routes.goal(ALGEBRA), Routes.goal("5b0e6c1e-0000-4000-8000-000000000043")), way.opened)
    }

    @Test
    fun `empty and off say what to send`() {
        show { LearningScreen(data("learning.empty"), way) }
        says("No goals yet.", "/learn Linear algebra")
        show { LearningScreen(data("learning.off"), way) }
        says("Learning is off", "/settings study on", "Earlier goals and reports are kept.")
        show { GoalScreen(data("learning-goal.off"), way, ALGEBRA) }
        says("Learning is off")
    }

    @Test
    fun `a goal has its topics, references and reports`() {
        val addresses = mutableListOf<String>()
        val browser = object : UriHandler { override fun openUri(uri: String) { addresses += uri } }
        show { CompositionLocalProvider(LocalUriHandler provides browser) { GoalScreen(data(), way, ALGEBRA) } }
        fact("Vector spaces", "not started")
        fact("Determinants", "skipped")
        fact("Linear algebra, chapter 2", "book · Matrices")
        fact("Matrices", "Sun, 7 Feb · partly done · 35 min")
        fact("Sets", "Fri, 5 Feb · quiz 9 of 10")
        says("/done Matrices 20 min")
        press("Matrix notes")
        assertEquals(listOf("https://example.org/matrices"), addresses)
    }

    @Test
    fun `no report is not 0 minutes`() {
        val fake = FakeRepository()
        val fresh = object : Repository by fake {
            override fun learning() = flowOf(Loaded(Learning(true, listOf(Goal("1", "New", GoalState.Active, null, null, 0, 0, 2, null, null, null, 0)))))
        }
        show { LearningScreen(data(fresh), way) }
        fact("New", "no time reported")
        fact("New", "0 of 2 topics done")
        silent("0 min")
    }

    @Test
    fun `a goal that is gone leads back to the list`() {
        show { GoalScreen(data(FakeRepository(problem = Problem.NotFound)), way, "x") }
        says("This goal was changed or archived.")
        press("All goals")
        assertEquals(1, way.backs)
    }

    @Test
    fun `the topics around the next one`() {
        fun topics(done: Int, all: Int) = List(all) { Topic("$it", it + 1, "$it", if (it < done) TopicState.Done else TopicState.Pending, null, null, null) }
        fun shown(done: Int, all: Int) = topics(done, all).around(5).map { it.position }
        assertEquals(listOf(1, 2, 3, 4, 5), shown(3, 8))
        assertEquals(listOf(5, 6, 7, 8, 9), shown(7, 12))
        assertEquals(listOf(8, 9, 10, 11, 12), shown(11, 12))
        assertEquals(listOf(1, 2, 3, 4, 5), shown(8, 8))
        assertEquals(listOf(1, 2), shown(0, 2))
        assertEquals(emptyList<Int>(), shown(0, 0))
    }
}
