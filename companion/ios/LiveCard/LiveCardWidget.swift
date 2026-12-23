// SprigCast Companion: how the live card looks on the lock screen and in the Dynamic Island (Petal's lock-v3).
// iOS 17 and newer has the buttons; iOS 16.2+ shows the card without them; older iPhones have no card.
import ActivityKit
import SwiftUI
import WidgetKit

@main
struct LiveCardBundle: WidgetBundle {
  var body: some Widget { LiveCardWidget() }
}

private let livePink = Color(red: 0xF0 / 255, green: 0x47 / 255, blue: 0x7F / 255)
private let deepGreen = Color(red: 0x1C / 255, green: 0x30 / 255, blue: 0x28 / 255)

private func nunito(_ size: CGFloat, heavy: Bool = true) -> Font {
  .custom(heavy ? "Nunito-ExtraBold" : "Nunito-Bold", size: size)
}

struct LiveCardWidget: Widget {
  var body: some WidgetConfiguration {
    ActivityConfiguration(for: LiveCardAttributes.self) { context in
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 10) {
          AppTile(size: 28)
          Text("SprigCast").font(nunito(17)).lineLimit(1)
          Spacer(minLength: 8)
          if !context.isStale { LivePill(since: context.attributes.startedAt) }
        }
        CardWords(state: context.state, stale: context.isStale)
        CardButtons(state: context.state)
      }
      .foregroundStyle(.white)
      .padding(16)
      .activityBackgroundTint(deepGreen.opacity(0.85))
      .activitySystemActionForegroundColor(.white)
    } dynamicIsland: { context in
      DynamicIsland {
        DynamicIslandExpandedRegion(.leading) {
          AppTile(size: 28).padding(.leading, 4)
        }
        DynamicIslandExpandedRegion(.trailing) {
          if !context.isStale { LivePill(since: context.attributes.startedAt) }
        }
        DynamicIslandExpandedRegion(.bottom) {
          VStack(alignment: .leading, spacing: 10) {
            CardWords(state: context.state, stale: context.isStale)
            CardButtons(state: context.state)
          }
          .foregroundStyle(.white)
        }
      } compactLeading: {
        AppTile(size: 22)
      } compactTrailing: {
        if context.isStale {
          EmptyView()
        } else {
          Clock(since: context.attributes.startedAt).font(nunito(13)).foregroundStyle(livePink).frame(width: 52)
        }
      } minimal: {
        AppTile(size: 22)
      }
      .keylineTint(livePink)
    }
  }
}

/// The time live, counted by iOS itself: right even while the app sleeps.
private struct Clock: View {
  let since: Date
  var body: some View {
    // (style: .timer turns into "1 hour, 2 min" on a dimmed always-on screen, and gets cut)
    Text(timerInterval: since...since.addingTimeInterval(360_000), countsDown: false).monospacedDigit().lineLimit(1).minimumScaleFactor(0.7).multilineTextAlignment(.center)
  }
}

private struct LivePill: View {
  let since: Date
  var body: some View {
    HStack(spacing: 6) {
      Circle().fill(.white).frame(width: 6, height: 6)
      Clock(since: since).font(nunito(14)).frame(width: 58)  // a timer takes all the width it can get
    }
    .foregroundStyle(.white)
    .padding(.horizontal, 10)
    .padding(.vertical, 5)
    .background(Capsule().fill(livePink))
  }
}

private struct AppTile: View {
  let size: CGFloat
  var body: some View {
    // the app's own icon, same as on Android's card
    Image("AppTile").resizable().scaledToFit().frame(width: size, height: size)
      .clipShape(RoundedRectangle(cornerRadius: size * 0.27, style: .continuous))
      .accessibilityHidden(true)
  }
}

private struct CardWords: View {
  let state: LiveCardAttributes.ContentState
  let stale: Bool
  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      // old: how many places, the bloom and even being live may no longer be true, so none of it shows
      Text(stale ? state.staleLine : state.title).font(nunito(17)).lineLimit(1).minimumScaleFactor(0.75)
      let line = stale ? "" : state.line
      if !line.isEmpty {
        Text(line).font(nunito(13, heavy: false)).opacity(0.8).lineLimit(1).minimumScaleFactor(0.75)
      }
    }
  }
}

private struct CardButtons: View {
  let state: LiveCardAttributes.ContentState
  var body: some View {
    // no word, no button: the PC may have no mic, or no bloom to stand by with
    if #available(iOS 17.0, *), !(state.muteWord + state.clipWord + state.standByWord).isEmpty {
      HStack(spacing: 8) {
        if !state.muteWord.isEmpty {
          Button(intent: LiveCardMuteIntent()) { Word(text: state.muteWord, on: state.muted) }
        }
        if !state.clipWord.isEmpty {
          Button(intent: LiveCardClipIntent()) { Word(text: state.clipWord, on: false) }
        }
        if !state.standByWord.isEmpty {
          Button(intent: LiveCardStandByIntent()) { Word(text: state.standByWord, on: state.standBy) }
        }
      }
      .buttonStyle(.plain)
    }
  }

  private struct Word: View {
    let text: String
    let on: Bool
    var body: some View {
      Text(text)
        .font(nunito(14))
        .lineLimit(1)
        .minimumScaleFactor(0.7)
        .padding(.horizontal, 6)
        .frame(maxWidth: .infinity, minHeight: 40)
        .foregroundStyle(on ? deepGreen : .white)
        .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(.white.opacity(on ? 0.92 : 0.18)))
    }
  }
}
