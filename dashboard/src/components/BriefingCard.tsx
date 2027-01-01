import { useEffect, useState } from "react";
import { CalendarDays, CloudSun } from "lucide-react";
import { api, type Briefing } from "../vega";

function eventTime(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function BriefingView({ b, now }: { b: Briefing; now: number }) {
  const upcoming = (b.events ?? []).filter((e) => e.all_day || new Date(e.end).getTime() > now);
  return (
    <>
      <p className="briefing-greeting">
        {b.greeting} <span className="muted-text">{b.date}</span>
      </p>

      <div className="briefing-row">
        <CloudSun size={14} className="blue-text" />
        {b.weather ? (
          <span>
            {b.weather.place} · <b>{b.weather.temp}°</b> {b.weather.conditions} · H {b.weather.high}° L{" "}
            {b.weather.low}°{b.weather.rain_chance >= 20 ? ` · ${b.weather.rain_chance}% rain` : ""}
          </span>
        ) : (
          <span className="muted-text">{b.weather_error ?? "No weather"}</span>
        )}
      </div>

      {/* No events and no error: this computer has no calendar (Linux), so leave the row out. */}
      {(b.events || b.calendar_error) && (
        <div className="briefing-row">
          <CalendarDays size={14} className="blue-text" />
          {b.calendar_error ? (
            <span className="muted-text">Calendar: {b.calendar_error}</span>
          ) : upcoming.length === 0 ? (
            <span className="muted-text">Calendar clear for the rest of today</span>
          ) : (
            <ul className="briefing-events">
              {upcoming.slice(0, 4).map((e) => (
                <li key={`${e.start}-${e.title}`}>
                  <span className="mono">{e.all_day ? "all day" : eventTime(e.start)}</span> {e.title}
                </li>
              ))}
              {upcoming.length > 4 && <li className="muted-text">+{upcoming.length - 4} more</li>}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

export function BriefingCard() {
  const [b, setB] = useState<Briefing | null>(null);
  const [loadedAt, setLoadedAt] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api<Briefing>("/api/briefing")
        .then((next) => {
          if (!alive) return;
          setB(next);
          setLoadedAt(Date.now());
        })
        .catch(() => alive && setFailed(true));
    load();
    const t = window.setInterval(load, 10 * 60 * 1000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, []);

  return (
    <section className="card briefing-card" aria-label="Today's briefing">
      <div className="card-head">
        <h2 className="row-title">
          <CalendarDays size={15} className="blue-text" />
          Today
        </h2>
      </div>
      {b ? (
        <BriefingView b={b} now={loadedAt} />
      ) : failed ? (
        <p className="empty">Restart VEGA Core to enable the briefing.</p>
      ) : (
        <div className="skeleton-lines">
          <div className="skel" />
          <div className="skel short" />
        </div>
      )}
    </section>
  );
}
