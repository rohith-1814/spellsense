package com.spellsense.ai

import android.accessibilityservice.AccessibilityService
import android.graphics.PixelFormat
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class SpellSenseAccessibilityService : AccessibilityService() {
    private val handler = Handler(Looper.getMainLooper())
    private val executor = Executors.newSingleThreadExecutor()
    private var latestRequest = 0
    private var overlay: View? = null
    private var overlayText: TextView? = null
    private var applyButton: Button? = null
    private data class PendingSuggestion(
        val snapshot: String,
        val start: Int,
        val end: Int,
        val replacement: String,
        val cursor: Int,
    )

    private var pendingGrammar: PendingSuggestion? = null

    private val analyzeAfterPause = Runnable { analyzeFocusedField() }

    override fun onServiceConnected() {
        super.onServiceConnected()
        createOverlay()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType != AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED) return
        if (event.packageName == packageName) return
        handler.removeCallbacks(analyzeAfterPause)
        handler.postDelayed(analyzeAfterPause, 850)
    }

    override fun onInterrupt() {
        handler.removeCallbacks(analyzeAfterPause)
        hideOverlay()
    }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        hideOverlay()
        executor.shutdownNow()
        super.onDestroy()
    }

    private fun analyzeFocusedField() {
        val node = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return
        try {
            if (!node.isEditable || isPasswordField(node)) return
            val text = node.text?.toString() ?: return
            val cursor = node.textSelectionStart
            if (text.isBlank() || text.length > MAX_TEXT_LENGTH || cursor !in 0..text.length) return
            val prefix = text.substring(0, cursor)
            val match = LAST_WORD_WITH_BOUNDARY.find(prefix) ?: return
            val word = match.groupValues[1]
            if (word.length < 2) return

            val requestId = ++latestRequest
            val endpoint = getSharedPreferences(MainActivity.PREFERENCES, MODE_PRIVATE)
                .getString(MainActivity.KEY_API_URL, MainActivity.DEFAULT_API_URL)
                ?.trimEnd('/')
                ?: MainActivity.DEFAULT_API_URL
            val token = getSharedPreferences(MainActivity.PREFERENCES, MODE_PRIVATE)
                .getString(MainActivity.KEY_ACCESS_TOKEN, null)
            if (token.isNullOrBlank()) {
                hideOverlay()
                return
            }
            val snapshot = text

            executor.execute {
                val result = requestCorrection(endpoint, token, snapshot)
                handler.post {
                    if (requestId != latestRequest) return@post
                    if (result == null) {
                        val current = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
                        try {
                            if (current?.text?.toString() == snapshot) {
                                showOverlay("SpellSense couldn't reach the correction server.", null)
                            }
                        } finally {
                            current?.recycle()
                        }
                    } else {
                        applyResult(snapshot, word, match.range.first, cursor, result)
                    }
                }
            }
        } finally {
            node.recycle()
        }
    }

    private fun applyResult(
        snapshot: String,
        typedWord: String,
        wordStart: Int,
        cursor: Int,
        result: JSONObject,
    ) {
        if (result.optBoolean("_disabled")) {
            showOverlay("Suggestions are disabled in your account settings.", null)
            return
        }
        val current = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return
        try {
            if (!current.isEditable || isPasswordField(current) || current.text?.toString() != snapshot) return
            val errors = result.optJSONArray("errors") ?: return
            for (index in 0 until errors.length()) {
                val error = errors.optJSONObject(index) ?: continue
                val original = error.optString("original")
                val corrected = error.optString("corrected")
                val category = error.optString("category")
                val confidence = error.optDouble("confidence", 0.0)
                if (corrected.isBlank()) continue

                if (category == "spelling" &&
                    original.equals(typedWord, ignoreCase = true) &&
                    snapshot.regionMatches(wordStart, original, 0, original.length, ignoreCase = true) &&
                    result.optBoolean("_autoCorrectSpelling", true) &&
                    confidence >= result.optDouble("_confidenceThreshold", MIN_AUTO_CORRECTION_CONFIDENCE)
                ) {
                    val replacement = preserveCase(typedWord, corrected)
                    val updated = snapshot.replaceRange(wordStart, wordStart + typedWord.length, replacement)
                    val updatedCursor = cursor + replacement.length - typedWord.length
                    if (setNodeText(current, updated, updatedCursor)) {
                        showOverlay("Spelling fixed: $typedWord → $replacement", null)
                    }
                    return
                }

                val start = error.optInt("start", -1)
                val end = error.optInt("end", -1)
                if (category == "punctuation" &&
                    result.optBoolean("_autoCorrectPunctuation") &&
                    confidence >= result.optDouble("_confidenceThreshold", MIN_AUTO_CORRECTION_CONFIDENCE) &&
                    start >= 0 && end == codePointCountAt(snapshot, cursor) && end > start
                ) {
                    val startIndex = snapshot.offsetByCodePoints(0, start)
                    val endIndex = snapshot.offsetByCodePoints(0, end)
                    if (snapshot.substring(startIndex, endIndex) != original) continue
                    val updated = snapshot.replaceRange(startIndex, endIndex, corrected)
                    val updatedCursor = cursor + corrected.length - original.length
                    if (setNodeText(current, updated, updatedCursor)) {
                        showOverlay("Punctuation corrected.", null)
                    }
                    return
                }

                if (category == "grammar" || category == "word_choice") {
                    if (start < 0 || end <= start || end > codePointCountAt(snapshot, cursor)) continue
                    val startIndex = snapshot.offsetByCodePoints(0, start)
                    val endIndex = snapshot.offsetByCodePoints(0, end)
                    if (snapshot.substring(startIndex, endIndex) != original) continue
                    pendingGrammar = PendingSuggestion(
                        snapshot = snapshot,
                        start = startIndex,
                        end = endIndex,
                        replacement = corrected,
                        cursor = cursor,
                    )
                    showOverlay("Suggestion: $original → $corrected", corrected)
                    return
                }
            }
        } finally {
            current.recycle()
        }

    }

    private fun codePointCountAt(text: String, utf16Offset: Int): Int =
        text.codePointCount(0, utf16Offset.coerceIn(0, text.length))

    private fun setNodeText(node: AccessibilityNodeInfo, text: String, selection: Int): Boolean {
        val arguments = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, arguments)) return false
        val selectionArguments = Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, selection.coerceIn(0, text.length))
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, selection.coerceIn(0, text.length))
        }
        node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, selectionArguments)
        return true
    }

    private fun isPasswordField(node: AccessibilityNodeInfo): Boolean {
        if (node.isPassword) return true
        val inputType = node.inputType
        val inputClass = inputType and InputType.TYPE_MASK_CLASS
        val variation = inputType and InputType.TYPE_MASK_VARIATION
        return (inputClass == InputType.TYPE_CLASS_TEXT &&
            variation in setOf(
                InputType.TYPE_TEXT_VARIATION_PASSWORD,
                InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD,
                InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD,
            )) ||
            (inputClass == InputType.TYPE_CLASS_NUMBER &&
                variation == InputType.TYPE_NUMBER_VARIATION_PASSWORD)
    }

    private fun preserveCase(original: String, replacement: String): String = when {
        original.all { !it.isLetter() || it.isUpperCase() } -> replacement.uppercase()
        original.firstOrNull()?.isUpperCase() == true ->
            replacement.replaceFirstChar { if (it.isLowerCase()) it.titlecase() else it.toString() }
        else -> replacement
    }

    private fun createOverlay() {
        val density = resources.displayMetrics.density
        val message = TextView(this).apply {
            textSize = 14f
            setTextColor(0xff252b3d.toInt())
            setPadding((14 * density).toInt(), (12 * density).toInt(), (14 * density).toInt(), (6 * density).toInt())
        }
        val action = Button(this).apply {
            text = "Apply suggestion"
            visibility = View.GONE
            setOnClickListener { applyPendingGrammar() }
        }
        val dismiss = Button(this).apply {
            text = "Dismiss"
            setOnClickListener { hideOverlay() }
        }
        val buttons = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(action)
            addView(dismiss)
        }
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding((8 * density).toInt(), (4 * density).toInt(), (8 * density).toInt(), (4 * density).toInt())
            setBackgroundColor(0xffffffff.toInt())
            elevation = 12 * density
            addView(message)
            addView(buttons)
        }
        overlayText = message
        applyButton = action
        overlay = card
        windowManager = getSystemService(WINDOW_SERVICE) as WindowManager
        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP
            y = (48 * density).toInt()
        }
    }

    private lateinit var windowManager: WindowManager
    private lateinit var params: WindowManager.LayoutParams

    private fun showOverlay(message: String, grammarText: String?) {
        val view = overlay ?: return
        overlayText?.text = message
        applyButton?.visibility = if (grammarText == null) View.GONE else View.VISIBLE
        if (view.parent == null) windowManager.addView(view, params)
        handler.removeCallbacks(hideOverlayRunnable)
        if (grammarText == null) handler.postDelayed(hideOverlayRunnable, 3500)
    }

    private val hideOverlayRunnable = Runnable { hideOverlay() }

    private fun hideOverlay() {
        overlay?.let { view ->
            if (view.parent != null) windowManager.removeView(view)
        }
        pendingGrammar = null
    }

    private fun applyPendingGrammar() {
        val pending = pendingGrammar ?: return
        val node = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return
        try {
            if (!node.isEditable || isPasswordField(node) || node.text?.toString() != pending.snapshot) return
            val updated = pending.snapshot.replaceRange(pending.start, pending.end, pending.replacement)
            val updatedCursor = pending.cursor + pending.replacement.length - (pending.end - pending.start)
            setNodeText(node, updated, updatedCursor)
            hideOverlay()
        } finally {
            node.recycle()
        }
    }

    private fun requestCorrection(endpoint: String, token: String, text: String): JSONObject? {
        var connection: HttpURLConnection? = null
        return try {
            connection = URL("$endpoint/auth/settings").openConnection() as HttpURLConnection
            connection.connectTimeout = 5000
            connection.readTimeout = 5000
            connection.setRequestProperty("Authorization", "Bearer $token")
            if (connection.responseCode !in 200..299) return null
            val settings = JSONObject(connection.inputStream.bufferedReader().use { it.readText() })
            connection.disconnect()
            connection = null
            if (!settings.optBoolean("corrections_enabled", true)) {
                return JSONObject().put("_disabled", true)
            }

            connection = URL("$endpoint/correct").openConnection() as HttpURLConnection
            connection.connectTimeout = 5000
            connection.readTimeout = 12000
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.setRequestProperty("Authorization", "Bearer $token")
            val payload = JSONObject().apply {
                put("text", text)
                put("mode", "general")
                put("language", "English")
                put("use_local_model", true)
            }
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            if (connection.responseCode !in 200..299) return null
            JSONObject(connection.inputStream.bufferedReader().use { it.readText() }).apply {
                put("_autoCorrectSpelling", settings.optBoolean("auto_correct_spelling", true))
                put("_autoCorrectPunctuation", settings.optBoolean("auto_correct_punctuation", false))
                put("_confidenceThreshold", settings.optDouble("confidence_threshold", MIN_AUTO_CORRECTION_CONFIDENCE))
            }
        } catch (_: Exception) {
            null
        } finally {
            connection?.disconnect()
        }
    }

    companion object {
        private const val MAX_TEXT_LENGTH = 10000
        private const val MIN_AUTO_CORRECTION_CONFIDENCE = 0.9
        private val LAST_WORD_WITH_BOUNDARY = Regex("([A-Za-z]+(?:['’][A-Za-z]+)?)([\\s.,!?;:])$")
    }
}
