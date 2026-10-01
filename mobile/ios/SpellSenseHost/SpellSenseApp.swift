import SwiftUI

@main
struct SpellSenseApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
        }
    }
}

private struct ContentView: View {
    @State private var serverURL = UserDefaults(suiteName: "group.com.spellsense.ai")?.string(forKey: "api_url") ?? "https://YOUR_API_HOST/api"
    @State private var email = ""
    @State private var password = ""
    @State private var status = ""
    @State private var isBusy = false
    @State private var isSignedIn = UserDefaults(suiteName: "group.com.spellsense.ai")?.string(forKey: "access_token") != nil

    private let sharedDefaults = UserDefaults(suiteName: "group.com.spellsense.ai")
    private let ink = Color(red: 0.12, green: 0.18, blue: 0.28)
    private let accent = Color(red: 0.14, green: 0.34, blue: 0.62)

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack(spacing: 13) {
                    Image(systemName: "textformat")
                        .font(.system(size: 20, weight: .bold))
                        .foregroundStyle(.white)
                        .frame(width: 48, height: 48)
                        .background(accent, in: RoundedRectangle(cornerRadius: 14))
                    VStack(alignment: .leading, spacing: 3) {
                        Text("SpellSense")
                            .font(.title2.bold())
                            .foregroundStyle(ink)
                        Text("A clearer way to write")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                }

                VStack(alignment: .leading, spacing: 10) {
                    Text("Writing support on iPhone")
                        .font(.title3.bold())
                        .foregroundStyle(ink)
                    Text("Sign in and enable the SpellSense keyboard to get spelling fixes and grammar suggestions while you type.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }

                VStack(alignment: .leading, spacing: 14) {
                    Text("Correction server")
                        .font(.headline)
                        .foregroundStyle(ink)
                    TextField("HTTPS API URL ending in /api", text: $serverURL)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                        .autocorrectionDisabled()
                        .textFieldStyle(.roundedBorder)

                    if isSignedIn {
                        Label("Signed in and ready to connect", systemImage: "checkmark.circle.fill")
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(Color(red: 0.13, green: 0.48, blue: 0.37))
                        Button("Sign out", role: .destructive, action: signOut)
                            .buttonStyle(.bordered)
                    } else {
                        TextField("Email address", text: $email)
                            .textInputAutocapitalization(.never)
                            .keyboardType(.emailAddress)
                            .autocorrectionDisabled()
                            .textFieldStyle(.roundedBorder)
                        SecureField("Password", text: $password)
                            .textFieldStyle(.roundedBorder)
                        HStack {
                            Button("Sign in") { authenticate(register: false) }
                                .buttonStyle(.borderedProminent)
                                .tint(accent)
                            Button("Create account") { authenticate(register: true) }
                                .buttonStyle(.bordered)
                        }
                    }
                    if !status.isEmpty {
                        Text(status)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityAddTraits(.updatesFrequently)
                    }
                }
                .padding(18)
                .background(.white, in: RoundedRectangle(cornerRadius: 18))
                .overlay(RoundedRectangle(cornerRadius: 18).stroke(Color(red: 0.88, green: 0.90, blue: 0.93)))

                VStack(alignment: .leading, spacing: 10) {
                    Label("Enable the keyboard", systemImage: "keyboard")
                        .font(.headline)
                        .foregroundStyle(ink)
                    Text("Open Settings → General → Keyboard → Keyboards → Add New Keyboard, then choose SpellSense. Enable Allow Full Access to let it securely contact your configured correction server.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("iOS shares only limited text context near the cursor with third-party keyboards. Secure fields and some apps disable them; SpellSense cannot read or monitor other apps’ screens.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(18)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color(red: 0.94, green: 0.96, blue: 0.98), in: RoundedRectangle(cornerRadius: 18))
            }
            .padding(22)
        }
        .background(Color(red: 0.96, green: 0.97, blue: 0.99).ignoresSafeArea())
        .disabled(isBusy)
    }

    private func authenticate(register: Bool) {
        guard let baseURL = normalizedBaseURL() else {
            status = "Enter a valid HTTPS API URL."
            return
        }
        guard !email.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !password.isEmpty else {
            status = "Enter your email and password."
            return
        }
        if register && password.count < 12 {
            status = "Use a password with at least 12 characters."
            return
        }
        guard let url = URL(string: "\(baseURL)/auth/\(register ? "register" : "login")") else { return }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["email": email, "password": password])
        isBusy = true
        URLSession.shared.dataTask(with: request) { data, response, error in
            DispatchQueue.main.async {
                isBusy = false
                guard error == nil, let http = response as? HTTPURLResponse, let data else {
                    status = error?.localizedDescription ?? "Could not reach the server."
                    return
                }
                guard (200..<300).contains(http.statusCode),
                      let payload = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let token = payload["access_token"] as? String
                else {
                    let payload = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
                    status = payload?["detail"] as? String ?? "Sign in failed."
                    return
                }
                sharedDefaults?.set(token, forKey: "access_token")
                sharedDefaults?.set(baseURL, forKey: "api_url")
                isSignedIn = true
                password = ""
                status = "Signed in. Add the SpellSense keyboard in iOS Settings to start using it."
            }
        }.resume()
    }

    private func signOut() {
        guard let token = sharedDefaults?.string(forKey: "access_token"),
              let baseURL = normalizedBaseURL(),
              let url = URL(string: "\(baseURL)/auth/logout")
        else {
            sharedDefaults?.removeObject(forKey: "access_token")
            isSignedIn = false
            status = "Signed out."
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        URLSession.shared.dataTask(with: request) { _, response, error in
            DispatchQueue.main.async {
                sharedDefaults?.removeObject(forKey: "access_token")
                isSignedIn = false
                if let error {
                    status = "Signed out on this device. Server sign-out could not be confirmed: \(error.localizedDescription)"
                } else if let response = response as? HTTPURLResponse, !(200..<300).contains(response.statusCode) {
                    status = "Signed out on this device. The server returned HTTP \(response.statusCode)."
                } else {
                    status = "Signed out."
                }
            }
        }.resume()
    }

    private func normalizedBaseURL() -> String? {
        let value = serverURL.trimmingCharacters(in: .whitespacesAndNewlines).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: value), url.scheme == "https", url.host != nil else { return nil }
        return value
    }
}
