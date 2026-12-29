# Loom Walkthrough Script — Spotter Weather-Aware Truck Routing

Target length: **about 7 minutes** (the brief allows 5–10). Read only the
quoted **Say** lines; everything else is stage direction. Each Say line
has its Bangla meaning in brackets so you always know what you are
saying. Speak slowly and clearly — the timings assume roughly
120–130 words per minute, with pauses while pages load.

## Before you press record

- [ ] Open the **hosted frontend** and run the Dallas, TX → Chicago, IL
      preset once. This wakes the free-tier backend, so the recorded run
      is fast. Then reload the page so the form is clean again.
- [ ] Check the departure field shows a time in the near future (it
      defaults to about one hour from now — do not change it).
- [ ] Open these tabs in order: 1) hosted app, 2) GitHub repository
      (README visible), 3) `routing/services.py` in the repo, scrolled
      near the risk thresholds, 4) a terminal where
      `python manage.py test` has already been run and shows 29 tests OK.
- [ ] Close notifications, zoom the browser to 100–110%, and do one
      silent practice click-through: preset → Find safest route → route
      cards → checkpoint popup → heatmap toggle → slider to +24 and +48.
- [ ] **Numbers:** the script uses the verified live run (2 routes,
      971.27 mi / 17.18 h / 40 checkpoints recommended, 922.29 mi /
      17.23 h / 38 checkpoints alternative, all low risk, 200 heatmap
      points). Weather and drive times change, so if your screen shows
      different numbers, read the numbers on your screen instead — never
      read a number that is not on screen.

---

## 0:00–0:45 — Introduction

**Show:** hosted app, clean form, mouse resting near the title
"Spotter Labs — Weather-Aware Truck Routing".

> "Hello, I am Nabinur Islam Roni, and this is my Spotter full-stack
> weather-aware truck routing application."
> [আমি নাবিনুর ইসলাম রনি, আর এটা আমার Spotter ফুল-স্ট্যাক ওয়েদার-অ্যাওয়্যার ট্রাক রাউটিং অ্যাপ।]

> "A dispatcher enters an origin, a destination, a departure time, and
> the load weight. The application compares up to three route
> alternatives, checks the forecast weather at checkpoints along each
> route, and recommends the safest corridor for that load."
> [ডিসপ্যাচার অরিজিন, ডেস্টিনেশন, ছাড়ার সময় আর লোডের ওজন দেন। অ্যাপ সর্বোচ্চ তিনটি রুট তুলনা করে, প্রতিটি রুটের চেকপয়েন্টে আবহাওয়ার পূর্বাভাস দেখে, আর ওই লোডের জন্য সবচেয়ে নিরাপদ করিডর সাজেস্ট করে।]

> "For a loaded truck, strong wind, heavy rain, or snow can turn a
> normal highway into a dangerous one, and the shortest route is not
> always the safest route."
> [লোডেড ট্রাকের জন্য জোর বাতাস, ভারী বৃষ্টি বা তুষার সাধারণ হাইওয়েকে বিপজ্জনক করতে পারে, আর সবচেয়ে ছোট রুট সবসময় সবচেয়ে নিরাপদ নয়।]

> "The backend is Django, the frontend is React with a Leaflet map, and
> routing and weather come from two free services, OSRM and
> Open-Meteo, with no API key."
> [ব্যাকএন্ড Django, ফ্রন্টএন্ড React আর Leaflet ম্যাপ, রাউটিং আর আবহাওয়া আসে দুটি ফ্রি সার্ভিস OSRM আর Open-Meteo থেকে, কোনো API key লাগে না।]

## 0:45–1:45 — Inputs and search

**Click:** the "Dallas, TX → Chicago, IL" preset chip. Point at each
field as you name it: origin, destination, departure, load slider,
sample interval. Then click **Find safest route** and let the loading
state show.

> "Let me run a real example. I will use the preset corridor from
> Dallas, Texas, to Chicago, Illinois."
> [একটা বাস্তব উদাহরণ চালাই। প্রিসেট করিডর Dallas, Texas থেকে Chicago, Illinois ব্যবহার করব।]

> "The departure time is about one hour from now, the load is
> thirty-five thousand pounds, and weather is sampled every
> twenty-five miles. The interval can also be ten or fifty miles."
> [ছাড়ার সময় এখন থেকে প্রায় এক ঘণ্টা পরে, লোড পঁয়ত্রিশ হাজার পাউন্ড, আর প্রতি পঁচিশ মাইলে আবহাওয়া নেওয়া হয়। ইন্টারভাল দশ বা পঞ্চাশ মাইলও হতে পারে।]

> "Behind this one click, the backend makes one OSRM call for route
> alternatives and one batched Open-Meteo call for the weather at every
> checkpoint. City names are resolved offline, so there is no
> geocoding call."
> [এই এক ক্লিকের পেছনে ব্যাকএন্ড রুটের জন্য একবার OSRM আর সব চেকপয়েন্টের আবহাওয়ার জন্য একবার ব্যাচ Open-Meteo কল করে। শহরের নাম অফলাইনে মেলে, তাই জিওকোডিং কল নেই।]

## 1:45–2:50 — Route cards and the recommendation

**Show:** the route cards on the left. Point at the Recommended badge,
then at the miles / drive time / ETA row and the risk bar of each card.
Click the alternative card once, then click the recommended card again.

> "OSRM returned two distinct alternatives for this corridor, so the app
> compares two routes. It never invents a third route."
> [এই করিডরের জন্য OSRM দুটি আলাদা বিকল্প দিয়েছে, তাই অ্যাপ দুটি রুট তুলনা করে। তৃতীয় রুট কখনো বানিয়ে দেয় না।]

> "The recommended route is nine hundred seventy-one point two seven
> miles, seventeen point one eight hours, with forty weather
> checkpoints. The alternative is nine hundred twenty-two point two
> nine miles, seventeen point two three hours, with thirty-eight
> checkpoints."
> [সাজেস্ট করা রুট ৯৭১.২৭ মাইল, ১৭.১৮ ঘণ্টা, ৪০টি আবহাওয়া চেকপয়েন্ট। বিকল্প রুট ৯২২.২৯ মাইল, ১৭.২৩ ঘণ্টা, ৩৮টি চেকপয়েন্ট।]

> "Today every checkpoint is low risk on both routes, so the dangerous
> miles and the average risk are tied. The shorter drive time decides,
> and that is why the longer route is recommended."
> [আজ দুই রুটের সব চেকপয়েন্টই low risk, তাই বিপজ্জনক মাইল আর গড় ঝুঁকি সমান। কম ড্রাইভ টাইম সিদ্ধান্ত দেয়, তাই লম্বা রুটটাই সাজেস্ট হয়েছে।]

> "The ranking is always safety first: fewest no-travel miles, then
> severe, then high, then average risk, and only then duration. A
> route with any no-travel miles can never beat a route with none."
> [র‍্যাংকিং সবসময় নিরাপত্তা আগে: সবচেয়ে কম no-travel মাইল, তারপর severe, তারপর high, তারপর গড় ঝুঁকি, সবশেষে সময়। no-travel মাইল থাকা রুট কখনো no-travel ছাড়া রুটকে হারাতে পারে না।]

> "Each card also breaks the route into miles by risk level, so the
> dispatcher can see exactly how many miles are low, moderate, high,
> severe, or no-travel, instead of trusting one single score."
> [প্রতিটি কার্ড রুটকে ঝুঁকি অনুযায়ী মাইলে ভাগ করে দেখায়, তাই ডিসপ্যাচার একটা স্কোরে ভরসা না করে ঠিক কত মাইল low, moderate, high, severe বা no-travel তা দেখতে পান।]

## 2:50–3:50 — Map and checkpoint detail

**Show:** the map. Point at the A and B pins and the risk legend.
Click a checkpoint marker near the middle of the recommended route so
its popup opens; point at mile, ETA, wind, rain, snow, and risk score.

> "On the map, the selected route is solid and the alternative is
> dashed, coloured by maximum risk, with origin and destination pins
> and a risk legend."
> [ম্যাপে সিলেক্ট করা রুট সলিড আর বিকল্পটা ড্যাশড, সর্বোচ্চ ঝুঁকি অনুযায়ী রঙ, অরিজিন-ডেস্টিনেশন পিন আর ঝুঁকির লেজেন্ড আছে।]

> "Each marker is a weather checkpoint. This popup shows the mile, the
> estimated arrival time at that point, and the forecast wind, rain,
> and snow for that hour, with the risk label and score."
> [প্রতিটি মার্কার একটা আবহাওয়া চেকপয়েন্ট। এই পপআপে মাইল, ওই জায়গায় পৌঁছানোর আনুমানিক সময়, আর ওই ঘণ্টার বাতাস, বৃষ্টি, তুষারের পূর্বাভাস, ঝুঁকির লেবেল আর স্কোর দেখা যায়।]

> "That timing matters: the weather is not checked only at departure,
> it is checked where the truck will actually be, hour by hour."
> [এই সময়টা গুরুত্বপূর্ণ: আবহাওয়া শুধু ছাড়ার সময়ে দেখা হয় না, ট্রাক ঘণ্টায় ঘণ্টায় যেখানে থাকবে সেখানে দেখা হয়।]

## 3:50–4:50 — Corridor heatmap, 0–48 hours

**Click:** the Corridor heatmap switch on. Point at the point count.
Drag the slider slowly to **+24 h**, pause, then to **+48 h**, pause.
Point at the valid-time label each time.

> "Next, the corridor heatmap. I switch it on, and for this trip it
> loads two hundred corridor points, in rows across the primary route,
> up to fifty miles on each side."
> [এরপর করিডর হিটম্যাপ। চালু করলে এই ট্রিপের জন্য দুইশো করিডর পয়েন্ট আসে, প্রধান রুটের দুই পাশে পঞ্চাশ মাইল পর্যন্ত সারি সারি।]

> "The slider moves the forecast hour from now up to forty-eight hours
> ahead. At plus twenty-four hours, and again at plus forty-eight, the
> valid time updates and the colours show where risk is moving."
> [স্লাইডার পূর্বাভাসের ঘণ্টা এখন থেকে আটচল্লিশ ঘণ্টা পর্যন্ত নেয়। প্লাস চব্বিশ ঘণ্টায়, আবার প্লাস আটচল্লিশে, valid time বদলায় আর রঙ দেখায় ঝুঁকি কোথায় সরে যাচ্ছে।]

> "The heatmap uses the same risk rules and the current load weight,
> so changing the load also changes the corridor colours."
> [হিটম্যাপ একই ঝুঁকির নিয়ম আর বর্তমান লোডের ওজন ব্যবহার করে, তাই লোড বদলালে করিডরের রঙও বদলায়।]

> "This helps a dispatcher decide not only which route, but also
> whether waiting a few hours makes the corridor safer."
> [এতে ডিসপ্যাচার শুধু কোন রুট তা নয়, কয়েক ঘণ্টা অপেক্ষা করলে করিডর নিরাপদ হয় কিনা তাও বুঝতে পারেন।]

## 4:50–5:50 — Load weight and the risk rules (code)

**Show:** back on the app, drag the load slider up (for example to
45,000 lb) but do not resubmit yet; then switch to the GitHub tab
showing `routing/services.py` and scroll slowly over the threshold
table in the module docstring and `classify_level`.

> "Load weight changes the answer in strong wind. Wind of forty-five
> to fifty-four miles per hour with a load over thirty thousand pounds
> is no-travel. Wind of thirty-five to forty-four with a load over
> forty thousand pounds is at least severe. And wind of fifty-five or
> more is no-travel at any load."
> [জোর বাতাসে লোডের ওজন উত্তর বদলে দেয়। ৪৫–৫৪ মাইল/ঘণ্টা বাতাস আর ৩০ হাজার পাউন্ডের বেশি লোড হলে no-travel। ৩৫–৪৪ বাতাস আর ৪০ হাজারের বেশি লোড হলে অন্তত severe। আর ৫৫ বা তার বেশি বাতাস যেকোনো লোডেই no-travel।]

> "Here in services.py are the exact thresholds for wind, rain, and
> snow. A checkpoint takes the worst of its three factors, then the
> load rules apply. On a calm day like today the result may stay low,
> and the application honestly shows that."
> [services.py-তে বাতাস, বৃষ্টি আর তুষারের exact threshold আছে। চেকপয়েন্ট তিনটি ফ্যাক্টরের সবচেয়ে খারাপটা নেয়, তারপর লোডের নিয়ম লাগে। আজকের মতো শান্ত দিনে ফল low-ই থাকতে পারে, অ্যাপ সেটাই সত্যভাবে দেখায়।]

## 5:50–6:35 — Architecture, caching, and tests

**Show:** GitHub README requirement checklist for a few seconds, then
the terminal tab with the finished test run. Point at "29 tests" / OK.

> "The README maps every requirement to its implementation, with setup,
> API examples, deployment steps, and honest limitations."
> [README-তে প্রতিটি requirement-এর implementation, সেটআপ, API উদাহরণ, ডিপ্লয়মেন্ট ধাপ আর সৎ সীমাবদ্ধতা আছে।]

> "Responses are cached for a few minutes, so a repeat request makes
> zero external calls and returned in about zero point zero two
> seconds in my live test."
> [রেসপন্স কয়েক মিনিট ক্যাশ থাকে, তাই repeat request-এ কোনো external call হয় না, আর আমার live test-এ প্রায় ০.০২ সেকেন্ডে ফিরেছে।]

> "The backend has twenty-nine automated tests covering the risk
> boundaries, load escalation, recommendation ordering, validation,
> and error handling, and they all pass without network access."
> [ব্যাকএন্ডে ঊনত্রিশটি automated test আছে — ঝুঁকির boundary, লোড escalation, recommendation ordering, validation আর error handling — সব পাস করে, নেটওয়ার্ক ছাড়াই।]

> "The frontend is hosted separately from the backend and calls it
> through a public API address, and the frontend production build also
> passes cleanly."
> [ফ্রন্টএন্ড ব্যাকএন্ড থেকে আলাদা হোস্ট করা, public API address দিয়ে কল করে, আর ফ্রন্টএন্ডের production build-ও পরিষ্কারভাবে পাস করে।]

## 6:35–7:15 — Limitations and closing

**Show:** back to the hosted app, recommended route and map in view.
End on the full app, not on code.

> "Honest limitations: OSRM uses a car profile, so truck height and
> weight restrictions are not modelled. City names resolve to city
> centres, the forecast is hourly, and the heatmap follows the primary
> route corridor."
> [সৎ সীমাবদ্ধতা: OSRM car profile ব্যবহার করে, তাই ট্রাকের উচ্চতা আর ওজনের restriction মডেল করা হয়নি। শহরের নাম শহরের কেন্দ্রে মেলে, পূর্বাভাস ঘণ্টাভিত্তিক, আর হিটম্যাপ প্রধান রুটের করিডর ধরে।]

> "Even with those limits, a dispatcher gets a clear, explainable
> answer: which corridor, how risky, where, and when. Thank you for
> watching."
> [এই সীমাবদ্ধতার মধ্যেও ডিসপ্যাচার পরিষ্কার, ব্যাখ্যাযোগ্য উত্তর পান: কোন করিডর, কতটা ঝুঁকি, কোথায়, আর কখন। দেখার জন্য ধন্যবাদ।]

---

## Recording tips

- If a page loads slowly, keep talking through the next Say line — do
  not restart for a two-second wait. Restart only if a search fails;
  first re-check that the backend health URL answers, then record again.
- Keep the cursor moving slowly to whatever you are naming; viewers
  follow the cursor, not the words.
- Finish under 10 minutes even with pauses. If you run long, shorten
  the pauses, not the limitation section.
