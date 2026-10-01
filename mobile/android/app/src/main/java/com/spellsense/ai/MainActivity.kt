package com.spellsense.ai

import android.accessibilityservice.AccessibilityServiceInfo
import android.app.Activity
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.ViewGroup
import android.view.accessibility.AccessibilityManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private lateinit var serviceStatus: TextView
    private lateinit var endpointInput: EditText
    private lateinit var emailInput: EditText
    private lateinit var passwordInput: EditText
    private lateinit var signInButton: Button
    private lateinit var registerButton: Button
    private lateinit var signOutButton: Button
    private lateinit var enableButton: Button
    private val networkExecutor = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(22), dp(20), dp(28))
            setBackgroundColor(Color.rgb(243, 246, 250))
        }
        val scroll = ScrollView(this).apply {
            addView(page)
            clipToPadding = false
        }

        page.addView(label("SPELLSENSE", 12, 0xff2457a7.toInt(), true))
        page.addView(label("Writing support, wherever you type.", 27, 0xff1e293b.toInt(), true, top = 8))
        page.addView(label(
            "Spelling fixes and grammar suggestions in supported Android apps.",
            15,
            0xff64748b.toInt(),
            top = 8,
        ))

        val serverCard = sectionCard("Correction server", "Use your secure SpellSense API address.") 
        endpointInput = input("https://your-server.example/api").apply {
            setText(preferences().getString(KEY_API_URL, DEFAULT_API_URL))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }
        serverCard.addView(endpointInput)
        serverCard.addView(actionButton("Save server address", primary = false) { saveServerUrl() })
        serverCard.addView(actionButton("Test connection", primary = false) { testServerConnection() })
        page.addView(serverCard)

        val accountCard = sectionCard("Your account", "Sign in to use your personal correction settings.")
        emailInput = input("Email address").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
        }
        passwordInput = input("Password").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        accountCard.addView(emailInput)
        accountCard.addView(passwordInput)
        signInButton = actionButton("Sign in", primary = true) { authenticate(register = false) }
        accountCard.addView(signInButton)
        registerButton = actionButton("Create account", primary = false) { authenticate(register = true) }
        accountCard.addView(registerButton)
        signOutButton = actionButton("Sign out", primary = false) { signOut() }
        accountCard.addView(signOutButton)
        page.addView(accountCard)

        val integrationCard = sectionCard("Use SpellSense across apps", "Enable Android's accessibility service to check compatible text fields.") 
        integrationCard.addView(label(
            "After you enable it, SpellSense checks the focused editable field when you finish a word. High-confidence spelling fixes follow your account settings; grammar and word-choice changes stay suggestions.",
            14,
            0xff475569.toInt(),
            top = 0,
        ))
        serviceStatus = label("Checking service status…", 14, 0xff64748b.toInt(), top = 14)
        integrationCard.addView(serviceStatus)
        enableButton = actionButton("Enable live corrections", primary = true) {
            if (preferences().getString(KEY_ACCESS_TOKEN, null).isNullOrBlank()) {
                Toast.makeText(this, "Sign in before enabling live corrections.", Toast.LENGTH_LONG).show()
            } else {
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
        }
        integrationCard.addView(enableButton)
        integrationCard.addView(label(
            "Compatibility depends on each app's text fields and Android accessibility support. Password fields are never checked.",
            12,
            0xff64748b.toInt(),
            top = 10,
        ))
        page.addView(integrationCard)

        page.addView(label(
            "Text in the focused field is sent to your configured server for analysis. SpellSense does not take screenshots.",
            12,
            0xff64748b.toInt(),
            top = 16,
        ))

        setContentView(scroll)
        updateAccountControls()
        updateServiceStatus()
    }

    override fun onResume() {
        super.onResume()
        if (::serviceStatus.isInitialized) updateServiceStatus()
        if (::signInButton.isInitialized) updateAccountControls()
    }

    private fun sectionCard(title: String, subtitle: String): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setBackgroundColor(Color.WHITE)
            elevation = dp(2).toFloat()
        }
        val params = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        ).apply { topMargin = dp(16) }
        val wrapper = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(label(title, 18, 0xff1e293b.toInt(), true))
            addView(label(subtitle, 13, 0xff64748b.toInt(), top = 5))
            addView(card, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { topMargin = dp(12) })
        }
        wrapper.layoutParams = params
        return wrapper
    }

    private fun label(
        text: String,
        size: Int,
        color: Int,
        bold: Boolean = false,
        top: Int = 0,
    ) = TextView(this).apply {
        this.text = text
        textSize = size.toFloat()
        setTextColor(color)
        if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
        setPadding(0, dp(top), 0, dp(4))
    }

    private fun input(hintText: String) = EditText(this).apply {
        hint = hintText
        singleLine = true
        textSize = 15f
        setTextColor(0xff1e293b.toInt())
        setHintTextColor(0xff94a3b8.toInt())
        setPadding(dp(12), dp(11), dp(12), dp(11))
        backgroundTintList = ColorStateList.valueOf(0xffcbd5e1.toInt())
        val params = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
        ).apply { topMargin = dp(10) }
        layoutParams = params
    }

    private fun actionButton(text: String, primary: Boolean, onClick: () -> Unit) =
        Button(this).apply {
            this.text = text
            isAllCaps = false
            textSize = 14f
            setTextColor(if (primary) Color.WHITE else 0xff2457a7.toInt())
            backgroundTintList = ColorStateList.valueOf(
                if (primary) 0xff2457a7.toInt() else 0xffedf3fb.toInt(),
            )
            setOnClickListener { onClick() }
            val params = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { topMargin = dp(8) }
            layoutParams = params
        }

    private fun saveServerUrl(): Boolean {
        val url = endpointInput.text.toString().trim().trimEnd('/')
        val isEmulator = url.startsWith("http://10.0.2.2:") || url == "http://10.0.2.2"
        val isHttps = url.startsWith("https://")
        if ((!isEmulator && !isHttps) || URL_REGEX.matches(url).not()) {
            showToast("Use HTTPS, except for the Android emulator URL.")
            return false
        }
        preferences().edit().putString(KEY_API_URL, url).apply()
        showToast("Correction server saved.")
        return true
    }

    private fun testServerConnection() {
        if (!saveServerUrl()) return
        val endpoint = preferences().getString(KEY_API_URL, DEFAULT_API_URL) ?: DEFAULT_API_URL
        serviceStatus.text = "Checking correction server…"
        networkExecutor.execute {
            val message = try {
                val connection = URL("$endpoint/health").openConnection() as HttpURLConnection
                connection.connectTimeout = 5000
                connection.readTimeout = 5000
                try {
                    connection.requestMethod = "GET"
                    if (connection.responseCode in 200..299) {
                        "Correction server is reachable."
                    } else {
                        "Server returned HTTP ${connection.responseCode}."
                    }
                } finally {
                    connection.disconnect()
                }
            } catch (exception: Exception) {
                exception.message ?: "Could not reach the server. Check its URL and network."
            }
            runOnUiThread { serviceStatus.text = message }
        }
    }

    private fun authenticate(register: Boolean) {
        if (!saveServerUrl()) return
        val email = emailInput.text.toString().trim()
        val password = passwordInput.text.toString()
        if (email.isBlank() || password.isBlank()) {
            showToast("Enter your email and password.")
            return
        }
        if (register && password.length < 12) {
            showToast("Use a password with at least 12 characters.")
            return
        }
        val endpoint = preferences().getString(KEY_API_URL, DEFAULT_API_URL) ?: DEFAULT_API_URL
        serviceStatus.text = if (register) "Creating your account…" else "Signing in…"
        networkExecutor.execute {
            val message = try {
                val connection = URL("$endpoint/auth/${if (register) "register" else "login"}")
                    .openConnection() as HttpURLConnection
                connection.connectTimeout = 5000
                connection.readTimeout = 15000
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                val payload = JSONObject().put("email", email).put("password", password)
                connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
                val responseCode = connection.responseCode
                val stream = if (responseCode in 200..299) connection.inputStream else connection.errorStream
                val response = stream?.bufferedReader()?.use { JSONObject(it.readText()) }
                    ?: JSONObject()
                connection.disconnect()
                if (responseCode !in 200..299) {
                    response.optString("detail", "Sign in failed.")
                } else {
                    val token = response.optString("access_token")
                    if (token.isBlank()) error("The server did not return a sign-in token.")
                    preferences().edit().putString(KEY_ACCESS_TOKEN, token).apply()
                    "Signed in as $email. Enable live corrections below."
                }
            } catch (exception: Exception) {
                exception.message ?: "Could not sign in to the correction server."
            }
            runOnUiThread {
                serviceStatus.text = message
                passwordInput.text.clear()
                updateAccountControls()
            }
        }
    }

    private fun signOut() {
        val token = preferences().getString(KEY_ACCESS_TOKEN, null)
        val endpoint = preferences().getString(KEY_API_URL, DEFAULT_API_URL) ?: DEFAULT_API_URL
        if (token == null) {
            updateAccountControls()
            return
        }
        serviceStatus.text = "Signing out…"
        networkExecutor.execute {
            var signOutError: String? = null
            try {
                val connection = URL("$endpoint/auth/logout").openConnection() as HttpURLConnection
                connection.requestMethod = "POST"
                connection.setRequestProperty("Authorization", "Bearer $token")
                if (connection.responseCode !in 200..299) {
                    signOutError = "Server sign-out failed (HTTP ${connection.responseCode})."
                }
                connection.disconnect()
            } catch (exception: Exception) {
                signOutError = exception.message ?: "Server sign-out failed."
            } finally {
                preferences().edit().remove(KEY_ACCESS_TOKEN).apply()
            }
            runOnUiThread {
                updateAccountControls()
                serviceStatus.text = signOutError?.let { "$it Local sign-out completed." } ?: "Signed out."
            }
        }
    }

    private fun updateAccountControls() {
        val signedIn = !preferences().getString(KEY_ACCESS_TOKEN, null).isNullOrBlank()
        signInButton.visibility = if (signedIn) ViewGroup.GONE else ViewGroup.VISIBLE
        registerButton.visibility = if (signedIn) ViewGroup.GONE else ViewGroup.VISIBLE
        signOutButton.visibility = if (signedIn) ViewGroup.VISIBLE else ViewGroup.GONE
        emailInput.visibility = if (signedIn) ViewGroup.GONE else ViewGroup.VISIBLE
        passwordInput.visibility = if (signedIn) ViewGroup.GONE else ViewGroup.VISIBLE
        enableButton.isEnabled = signedIn
        if (signedIn) {
            emailInput.setText("Signed in on this device")
        } else if (emailInput.text.toString() == "Signed in on this device") {
            emailInput.text.clear()
        }
    }

    private fun updateServiceStatus() {
        val manager = getSystemService(ACCESSIBILITY_SERVICE) as AccessibilityManager
        val enabled = manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
            .any {
                it.resolveInfo.serviceInfo.packageName == packageName &&
                    it.resolveInfo.serviceInfo.name == SpellSenseAccessibilityService::class.java.name
            }
        serviceStatus.text = when {
            preferences().getString(KEY_ACCESS_TOKEN, null).isNullOrBlank() ->
                "Sign in to SpellSense, then enable the service in Android Accessibility settings."
            enabled -> "Live corrections are enabled. Manage access in Android Accessibility settings."
            else -> "Live corrections are off. Android will ask you to enable the SpellSense service."
        }
    }

    private fun showToast(message: String) =
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun preferences() = getSharedPreferences(PREFERENCES, MODE_PRIVATE)

    override fun onDestroy() {
        networkExecutor.shutdownNow()
        super.onDestroy()
    }

    companion object {
        const val PREFERENCES = "spellsense_settings"
        const val KEY_API_URL = "api_url"
        const val KEY_ACCESS_TOKEN = "access_token"
        const val DEFAULT_API_URL = "http://10.0.2.2:8000/api"
        private val URL_REGEX = Regex("https://[^\\s]+|http://10\\.0\\.2\\.2(?::[0-9]+)?")
    }
}
