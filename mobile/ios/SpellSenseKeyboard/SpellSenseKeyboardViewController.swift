import UIKit

final class SpellSenseKeyboardViewController: UIInputViewController {
    private let statusLabel = UILabel()
    private let suggestionButton = UIButton(type: .system)
    private var pendingSuggestion: (before: String, original: String, corrected: String, boundary: String)?
    private var requestTask: URLSessionDataTask?
    private var debounceTask: DispatchWorkItem?
    private let sharedDefaults = UserDefaults(suiteName: "group.com.spellsense.ai")

    override func viewDidLoad() {
        super.viewDidLoad()
        configureView()
    }

    override func viewWillDisappear(_ animated: Bool) {
        debounceTask?.cancel()
        requestTask?.cancel()
        super.viewWillDisappear(animated)
    }

    override func textDidChange(_ textInput: UITextInput?) {
        super.textDidChange(textInput)
        scheduleAnalysis()
    }

    override func textWillChange(_ textInput: UITextInput?) {
        super.textWillChange(textInput)
        pendingSuggestion = nil
        suggestionButton.isHidden = true
    }

    private func configureView() {
        view.backgroundColor = UIColor(red: 0.96, green: 0.97, blue: 0.99, alpha: 1)
        view.heightAnchor.constraint(equalToConstant: 52).isActive = true
        statusLabel.text = "SpellSense is ready"
        statusLabel.font = .systemFont(ofSize: 13, weight: .medium)
        statusLabel.textColor = .secondaryLabel
        statusLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        suggestionButton.titleLabel?.font = .systemFont(ofSize: 13, weight: .semibold)
        suggestionButton.isHidden = true
        suggestionButton.addTarget(self, action: #selector(applySuggestion), for: .touchUpInside)

        let nextKeyboardButton = UIButton(type: .system)
        nextKeyboardButton.setTitle("🌐", for: .normal)
        nextKeyboardButton.titleLabel?.font = .systemFont(ofSize: 20)
        nextKeyboardButton.addTarget(self, action: #selector(handleInputModeList(from:with:)), for: .allTouchEvents)

        let row = UIStackView(arrangedSubviews: [statusLabel, suggestionButton, nextKeyboardButton])
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 10
        row.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(row)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 12),
            row.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -12),
            row.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
    }

    private func scheduleAnalysis() {
        debounceTask?.cancel()
        requestTask?.cancel()
        pendingSuggestion = nil
        suggestionButton.isHidden = true
        guard hasFullAccess else {
            statusLabel.text = "Enable Full Access to check text"
            return
        }
        guard sharedDefaults?.string(forKey: "access_token") != nil else {
            statusLabel.text = "Sign in to SpellSense to enable checks"
            return
        }
        guard let before = textDocumentProxy.documentContextBeforeInput,
              before.count <= 10000,
              let match = Self.lastWordWithBoundary.firstMatch(in: before),
              let wordRange = Range(match.range(at: 1), in: before),
              let boundaryRange = Range(match.range(at: 2), in: before)
        else {
            statusLabel.text = "SpellSense is ready"
            return
        }

        let word = String(before[wordRange])
        let boundary = String(before[boundaryRange])
        let task = DispatchWorkItem { [weak self] in
            self?.requestCorrection(before: before, word: word, boundary: boundary)
        }
        debounceTask = task
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.7, execute: task)
        statusLabel.text = "Checking…"
    }

    private func requestCorrection(before: String, word: String, boundary: String) {
        guard let token = sharedDefaults?.string(forKey: "access_token"),
              let baseURL = sharedDefaults?.string(forKey: "api_url"),
              let settingsURL = URL(string: "\(baseURL)/auth/settings")
        else {
            statusLabel.text = "Sign in to SpellSense to enable checks"
            return
        }
        var settingsRequest = URLRequest(url: settingsURL)
        settingsRequest.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        settingsRequest.timeoutInterval = 8
        requestTask = URLSession.shared.dataTask(with: settingsRequest) { [weak self] data, response, error in
            guard let self else { return }
            guard error == nil,
                  let httpResponse = response as? HTTPURLResponse,
                  (200..<300).contains(httpResponse.statusCode),
                  let data,
                  let settings = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            else {
                DispatchQueue.main.async { self.statusLabel.text = "Sign in again in the SpellSense app" }
                return
            }
            guard settings["corrections_enabled"] as? Bool ?? true else {
                DispatchQueue.main.async { self.statusLabel.text = "Suggestions are disabled in settings" }
                return
            }
            self.sendCorrection(
                baseURL: baseURL,
                token: token,
                settings: settings,
                before: before,
                word: word,
                boundary: boundary
            )
        }
        requestTask?.resume()
    }

    private func sendCorrection(
        baseURL: String,
        token: String,
        settings: [String: Any],
        before: String,
        word: String,
        boundary: String
    ) {
        guard let url = URL(string: "\(baseURL)/correct") else {
            DispatchQueue.main.async { self.statusLabel.text = "Set a valid SpellSense server URL" }
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 12
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.httpBody = try? JSONSerialization.data(withJSONObject: [
            "text": before,
            "mode": "general",
            "language": "English",
            "use_local_model": true,
        ])

        requestTask = URLSession.shared.dataTask(with: request) { [weak self] data, response, error in
            DispatchQueue.main.async {
                guard let self else { return }
                guard error == nil,
                      let httpResponse = response as? HTTPURLResponse,
                      (200..<300).contains(httpResponse.statusCode),
                      let data,
                      let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
                else {
                    self.statusLabel.text = "SpellSense unavailable"
                    return
                }
                self.displayCorrection(
                    result,
                    settings: settings,
                    before: before,
                    word: word,
                    boundary: boundary
                )
            }
        }
        requestTask?.resume()
    }

    private func displayCorrection(
        _ result: [String: Any],
        settings: [String: Any],
        before: String,
        word: String,
        boundary: String
    ) {
        guard textDocumentProxy.documentContextBeforeInput == before,
              let errors = result["errors"] as? [[String: Any]]
        else {
            statusLabel.text = "SpellSense is ready"
            return
        }

        for error in errors {
            guard let original = error["original"] as? String,
                  let corrected = error["corrected"] as? String,
                  let confidence = error["confidence"] as? Double,
                  let category = error["category"] as? String
            else { continue }

            if category == "spelling",
               original.caseInsensitiveCompare(word) == .orderedSame,
               (settings["auto_correct_spelling"] as? Bool ?? true),
               confidence >= (settings["confidence_threshold"] as? Double ?? 0.9) {
                replaceSuffix(original: word, with: preserveCase(word, corrected), boundary: boundary)
                statusLabel.text = "Spelling corrected"
                return
            }

            if category == "punctuation",
               (settings["auto_correct_punctuation"] as? Bool ?? false),
               confidence >= (settings["confidence_threshold"] as? Double ?? 0.9),
               before.hasSuffix(original) {
                replaceSuffix(original: original, with: corrected, boundary: "")
                statusLabel.text = "Punctuation corrected"
                return
            }

            if category != "spelling",
               before.hasSuffix(original + boundary) {
                pendingSuggestion = (before, original, corrected, boundary)
                suggestionButton.setTitle("\(original) → \(corrected)", for: .normal)
                suggestionButton.isHidden = false
                statusLabel.text = "Grammar suggestion"
                return
            }
        }
        statusLabel.text = "No spelling issue found"
    }

    private func replaceSuffix(original: String, with corrected: String, boundary: String) {
        let proxy = textDocumentProxy
        guard proxy.documentContextBeforeInput?.hasSuffix(original + boundary) == true else { return }
        for _ in boundary { proxy.deleteBackward() }
        for _ in original { proxy.deleteBackward() }
        proxy.insertText(corrected + boundary)
    }

    @objc private func applySuggestion() {
        guard let suggestion = pendingSuggestion,
              textDocumentProxy.documentContextBeforeInput == suggestion.before,
              suggestion.before.hasSuffix(suggestion.original + suggestion.boundary)
        else {
            pendingSuggestion = nil
            suggestionButton.isHidden = true
            statusLabel.text = "Text changed; suggestion dismissed"
            return
        }
        replaceSuffix(
            original: suggestion.original,
            with: suggestion.corrected,
            boundary: suggestion.boundary
        )
        pendingSuggestion = nil
        suggestionButton.isHidden = true
        statusLabel.text = "Suggestion applied"
    }

    private func preserveCase(_ original: String, _ replacement: String) -> String {
        if original.allSatisfy({ !$0.isLetter || $0.isUppercase }) {
            return replacement.uppercased()
        }
        if original.first?.isUppercase == true {
            return replacement.prefix(1).uppercased() + replacement.dropFirst()
        }
        return replacement
    }

    private static let lastWordWithBoundary = try! NSRegularExpression(
        pattern: #"([A-Za-z]+(?:['’][A-Za-z]+)?)([\s.,!?;:])$"#
    )
}
