# The Build Smart rulebook

This file is what the Build Smart AI Assistant searches when a homeowner asks how Build Smart works
(the RAG part, version 8). Every "## " heading starts one section, and one section is one search
unit. Under each heading:

- id: a short name that never changes (the tests and the eval questions use it)
- source: where the rule comes from: the Build Smart app design (the screen or flow), the app's Terms
  and Conditions screen, the project owner (where the design is silent),
  an assistant rule (the rules in agent.py), or the code (tools.py, architect.py)
- questions: a few ways people ask about it, in English and Roman Urdu. They help the search
  find the section. Gemini never sees them; it sees the heading, the source and the text.

The numbers here must match the code. test_rules.py checks them against tools.py and
architect.py, so a changed limit cannot leave an old number in this file. After editing, run
`uv run rag.py --build` so the changed sections get new embeddings.

## What Build Smart is
id: about-build-smart
source: The pages of this app; Terms and Conditions, section 2
questions: What is Build Smart? | Build Smart kya hai? | What can I do on this app? | Is there a mobile app to install?

Build Smart is a platform that connects homeowners with architects. It is a web app with three
sides: the homeowner's page with this assistant, the architect side and the admin panel. It runs in
the browser of a computer or a phone, so there is nothing to install. A homeowner can search
architects, look at their profiles and portfolios, book a consultation, hire an architect, accept
the architect's agreement, get the drawings, request site visits and read site visit reports.
Architects use it to show their work, answer requests, send agreements and drawings, and write site
visit reports.

## What the Build Smart AI Assistant can do
id: assistant-can-do
source: Assistant rules (the tools in agent.py); Slack in the Account section
questions: What can you do? | Aap kya kya kar sakte ho? | How can the assistant help me? | What features do you have? | Are you on WhatsApp or in Slack?

The Build Smart AI Assistant helps the homeowner in the chat. It can find architects, show
free consultation slots, send a consultation request, check the homeowner's requests and their
status, send a hire request, show an architect's portfolio, show the agreement and record the
homeowner's own accept or reject, request a site visit from the homeowner's own project
architect, show
site visit reports, show the architect's drawings, ask the architect for a drawing, pass on
what should change in it or record the homeowner's own approval, and answer questions about
Build Smart's rules from this rulebook. It works on this page, and also in Slack, as a direct
message, when Slack is shown under Account. It is not on WhatsApp.

## What the assistant cannot do
id: assistant-cannot-do
source: Assistant rule 6
questions: Can you cancel my booking? | Meri booking cancel kar do | Can you accept it for the architect?

The assistant cannot cancel a consultation, a hire request or a site visit.
Homeowners cannot cancel a booking or a request in this app either: to call one off, they ask
their architect. There is one exception: a site visit request for which the architect suggested
another time. What the assistant can do is to ask the architect for another time. The assistant cannot
accept or reject anything for an architect: only the architect accepts or rejects requests, on
the architect side of the app (or, for a site visit, with the buttons in the email). The only
decision the assistant records is the homeowner's own: on their agreement, on a drawing, and on a
time the architect suggested for a site visit.

## Cancelling a consultation request
id: cancel-consultation
source: Assistant rule 6 (this app has no cancel for homeowners)
questions: How do I cancel my consultation? | Consultation cancel kaise karun? | Can I call off my booking?

Homeowners cannot cancel a consultation request, a hire request or a site visit request in this
app, and the assistant cannot cancel one in the chat. To call one off, the homeowner asks their
architect. There is one exception: a site visit request for which the architect suggested another time
can be cancelled as the answer to that time.

## Why people make the decisions
id: human-decisions
source: Assistant design (the human approval step); Build Smart app design (Why people make the decisions)
questions: Why can't you approve it yourself? | Aap khud approve kyun nahi karte? | Who decides on my request?

Decisions that cause problems when they are wrong are made by people. The architect accepts or
rejects consultations, hire requests and site visits, and the homeowner accepts or rejects the
agreement. The assistant prepares and sends requests, reads the records and explains the rules,
but it never makes these decisions for anyone.

## Can the assistant make mistakes?
id: assistant-mistakes
source: Assistant design (the reply check and the confirm step)
questions: Can you make mistakes? | Kya aap ghalti kar sakte ho? | Can I trust your answers? | Are your answers always correct or right?

Yes. The assistant is an AI, so it can misunderstand a message or say something in the wrong way.
That is why the app checks each reply before it is shown, takes the facts from Build Smart's
records and this rulebook, and saves nothing before the homeowner says yes to a card with the
names, the date and the time. Read the card before you say yes. When a reply looks wrong, ask
again in other words, or press thumbs down under it, so that the Build Smart team sees it.

## Reaching a person of Build Smart
id: contact-team
source: The project owner (no such contact is given in this app)
questions: I want to talk to a real person | Kya main kisi insaan se baat kar sakta hoon? | Where is your office? | Aap ka office kahan hai? | Can I call or email somebody of Build Smart? | Do you have a helpline?

This chat is with the assistant, not with a person, and it cannot pass a chat on to one. An office
address, a phone number, an email address and opening hours of Build Smart are not given in this
app. The Build Smart team reads what somebody sends with Report a problem, under Account in the
menu on the left, and answers under Updates. For a question about a request or a project, the
homeowner talks to their architect, for example at the consultation.

## Languages
id: languages
source: Assistant rules 10 to 14
questions: Which languages do you speak? | Kya aap Urdu mein baat karte ho? | Can I write in Roman Urdu? | How do I change the language of the page?

The assistant works in English, Urdu in Urdu script, and Roman Urdu (Urdu written in English
letters). The Language switch at the top of the sidebar, and on the login page, has Auto, English,
Roman Urdu and Urdu. On Auto the assistant replies in the same language and script as the
homeowner's latest message. With a chosen language the page and every reply are in it, whatever
the homeowner types. Names, dates and amounts stay exactly as Build Smart saves them. A message in another language gets one
short reply in all three languages (English, Roman Urdu and Urdu script): that the assistant can
help in English, Urdu or Roman Urdu.

## Who uses Build Smart
id: roles
source: Build Smart app design (Who uses Build Smart)
questions: Who uses Build Smart? | Client aur architect mein kya farq hai? | What roles are there?

There are three roles. A homeowner (also called a client) searches architects, books
consultations, hires an architect and follows the project. An architect keeps a profile and a
portfolio, answers consultation, hire and site visit requests, sends agreements and drawings, and
writes site visit reports. An admin watches the platform from the admin panel. A person signs up as
a homeowner or as an architect, and each role sees only its own screens.

## Signing up
id: sign-up
source: Terms and Conditions, section 1; Build Smart app design (Signing up)
questions: Who can sign up on Build Smart? | Account kaise banaun? | Is there an age limit? | How can I join Build Smart as an architect? | Main architect hoon, Build Smart mein kaise shamil ho sakta hoon?

A person must be at least 18 years old to register and use Build Smart. To create an account,
they say whether they want to build or are an architect, and enter an email and a password. A
homeowner adds their name and city. An architect fills in a few more steps: name, city, title and
phone number, then the work experience, the kinds of work, the rate per square foot and the
working hours, then a portfolio PDF. The Build Smart team looks at every new architect before
homeowners can find them. Each user keeps their account information accurate and their login
details safe.

## Your own account, your own decisions
id: own-account
source: The code (accounts.py); Build Smart app design (Reviewing and deciding on the agreement)
questions: Can my father, my wife or my brother accept the agreement for me? | Kya koi aur meri taraf se agreement accept kar sakta hai? | Can two people have accounts for the same project? | Can I use Build Smart from another country?

A request or a decision belongs to the account that is signed in. Only the homeowner's own accept
or reject on an agreement counts: nobody else can decide for them, also not a parent, a brother
or a sister, and a login is never given to anybody else. The assistant works in a browser, so a
homeowner who lives in another country can read the agreement and decide there. A project belongs
to the one account that sent the hire request. Build Smart has no shared project for two
accounts.

## The steps from search to project
id: journey
source: Build Smart app design (The steps from search to project); the project owner (the end of a project)
questions: How does Build Smart work step by step? | Poora process kya hai? | What are all the steps?

The usual journey has these steps, and each one opens only after the one before it:
- Find an architect and look at their portfolio.
- Book a consultation. The architect accepts or rejects the request.
- Meet the architect at the consultation. The architect then marks the meeting as held.
- After the meeting, send a hire request. The architect accepts or rejects it.
- The architect sends an agreement with the final cost and the timeline.
- The homeowner accepts or rejects the agreement. Accepting it starts the project.
- During the project, request site visits and read the architect's visit reports.
- When the work is finished, the homeowner marks the project complete, the architect confirms
  it, and the homeowner rates the architect. This version of the app does not have this last step yet.

## Finding an architect
id: find-architects
source: Build Smart app design (Finding an architect); assistant rule 9
questions: How do I find an architect? | Peshawar mein architect kaise dhoondun? | Can I filter architects by price?

A homeowner can search by city, by kind of work and by the highest rate they want to pay per
square foot. Only architects who are taking new projects appear in the search. Before searching,
the assistant asks what kind of project it is (a house, a shop or office, or interior work)
unless that is already clear. The plot or covered area is optional; when it is given, the
search also shows a design fee estimate.

## Kinds of work
id: project-types
source: Assistant rules 9 and 12
questions: What kinds of projects do architects do? | Residential aur commercial mein kya farq hai? | Do you have interior designers?

Searches use three main kinds of work: Residential (a house, villa or home), Commercial (a
shop, office or plaza) and Interior (inside design only, like a kitchen or a lounge). Some
architects also list Healthcare, Education, Hospitality, Heritage, Cultural, Religious or Civic
work in their profiles and portfolios.

## What an architect's profile shows
id: architect-profile
source: Build Smart app design (What an architect's profile shows); the assistant's architect data
questions: What does an architect's profile show? | Architect ki profile mein kya hota hai? | Where can I see an architect's experience?

An architect's profile shows their title, city, kinds of work, years of experience, rating and
number of reviews, their rate in PKR per square foot, and their portfolio. The homeowner can
open or download the portfolio PDF to judge the architect's past work. When a portfolio does not
state the years of experience, the assistant says they are not stated.

## Portfolios as evidence
id: portfolio
source: Assistant rule 20; Build Smart app design (Portfolios as evidence)
questions: Why should I choose this architect? | Is architect ka kaam dikhao | Show me their past projects

When a homeowner asks why to choose an architect, or wants to see their work, the assistant
shows evidence from the architect's own portfolio: title, city, years of experience, kinds of
work, and projects with their type, city, year and size. It says clearly which projects are
built or real client work and which are university (academic) projects. Anything the portfolio
does not give is called "not stated".

## Build Smart does not rank architects
id: no-ranking
source: Assistant rule 21
questions: Who is the best architect? | Sab se acha architect kaun hai? | Which architect do you recommend?

Build Smart does not rank architects, and the assistant never says who is the best, better or
most suitable. It shows the facts side by side (portfolio projects, experience, rating and
rate) and the homeowner decides. The homeowner can ask for another architect's portfolio to
compare the two.

## Ratings and reviews
id: ratings-reviews
source: Build Smart app design (Ratings and reviews); the project owner; assistant rule 23
questions: How do ratings work? | Review kaise likhun? | What does New (0 reviews) mean?

A review belongs to the end of a project: once the architect confirms that the project is
complete, the homeowner gives a star rating and a short comment, good or bad. This version of the
app has no page for that yet, so a homeowner cannot leave a review now. An architect's profile
shows the average rating and the number of reviews, so homeowners can judge reliability, quality of
work and communication. A rating of "New (0 reviews)" means the architect has no reviews yet; it is
neither good nor bad. The assistant cannot write a review for the homeowner.

## Are architects verified?
id: architect-verification
source: The code (architect_signup.py); Build Smart app design (Are architects verified?)
questions: Are the architects verified? | Kya architects verified hain? | How do I know an architect is genuine?

The Build Smart team looks at every architect who signs up, before homeowners can find them: at
the profile, the work experience and the portfolio PDF. An admin approves the architect, or gives
the sign-up back and says what has to change. This is no check of a licence or of a registration
as a professional. The homeowner still
judges an architect from their portfolio (built work and university projects), experience,
rating and reviews, and meets them at the consultation before hiring. The assistant shows these
facts and never ranks architects.

## Rates
id: rates
source: Build Smart app design (Rates); assistant rules 8 and 22; Terms and Conditions, section 4
questions: How much does an architect charge? | Architect ka rate kitna hai? | Are the rates fixed?

Each architect sets a rate in PKR per square foot. Rates in the search are estimates and may
vary with the project's scope. Rates are negotiable: the homeowner can discuss the fee with the
architect. The final cost of the project is the amount written in the agreement that the
architect sends, and the homeowner pays the architect directly: Build Smart does not handle
payments.

## Payments
id: payments
source: Terms and Conditions, section 4; the project owner
questions: How do I pay the architect? | Architect ko payment kaise karun? | Can I pay online in the app? | Is Build Smart free to use? | Kya Build Smart use karne ki koi fees hai?

Build Smart is free for homeowners and for architects: signing up and using the app cost nothing.
There is no payment inside the app: Build Smart does not handle payments between homeowners and
architects. The homeowner pays the architect directly, during or after the meeting: the
consultation fee and the architect's service charges. The assistant never takes or asks for a
payment.

## Design fee estimate
id: fee-estimate
source: Assistant tool find_architects (action search)
questions: How much will the design of my house cost? | Mere plot ka design kitne ka padega? | Can you estimate the architect's fee?

When the homeowner gives the plot or covered area in square feet, the assistant estimates the
design fee by multiplying the architect's rate per square foot by that area. Python does this
arithmetic, not the AI. It is an estimate only: the real fee is agreed with the architect and
written in the agreement.

## Architects not taking new projects
id: not-taking-projects
source: Assistant rule 26
questions: Why is an architect missing from the search? | Ye architect list mein kyun nahi hai? | Can I book an architect who is not available?

Some architects are on Build Smart but are not taking new projects right now. They do not appear
in search results and have no consultation slots, so they cannot be booked. Their portfolio can
still be shown for reference.

## Booking a consultation
id: consultation-booking
source: Build Smart app design (Booking a consultation); assistant rules 4 and 16
questions: How do I book a consultation? | Consultation kaise book karun? | Architect se meeting kaise rakhun?

To book a consultation (the first meeting with an architect), the homeowner chooses an architect
and one of that architect's free dates and times, and can add a message about the project. The assistant needs the homeowner's
name, the architect, the date and the time, and checks that the slot is still free. The request
goes to the architect as pending; the architect accepts or rejects it, and the homeowner gets a
notification with the answer.

## Free consultation slots and working hours
id: consultation-slots
source: Assistant rules 2 and 3; tool find_architects (action free_times); working hours (working_hours.csv, version 9)
questions: When is the architect free? | Kal kaun free hai? | Show me the free times | What are the architect's working hours? | Why is this time not available? | Sunday ko consultation ho sakti hai?

Each architect has working days and working hours. Most architects take consultations Monday to
Saturday, 10 AM to 6 PM, with a break at 1 PM; some work Monday to Friday or start later. A
consultation slot is one hour long and starts on the hour, so the usual slots are 10 AM, 11 AM,
12 PM, 2 PM, 3 PM, 4 PM and 5 PM. No architect takes consultations on Sunday. A consultation can
be booked up to 30 days ahead. Only free slots that are still ahead are offered, never a time
when the architect is on a site visit or already booked. When the homeowner gives only a date or
only a time, the assistant shows every architect who is free then. When the time they want is
not free, the assistant says why in one line (a day off, outside the working hours, already
booked, more than 30 days ahead) and offers that architect's nearest free times.

## Consultation request rules
id: consultation-rules
source: Assistant tool consultation (action book); the architect side (architect.py)
questions: Can I book two consultations with the same architect? | Doosri booking kyun nahi ho rahi? | What if the architect rejects my consultation?

A homeowner can have only one open (pending or accepted) consultation with the same architect at
a time. An architect cannot accept a consultation whose time has already passed. A request that is
still waiting when its time has passed had no answer: it no longer blocks a new request to the
same architect. When an
architect rejects a consultation, its time slot opens again for others if it is still ahead,
and the homeowner can book another time. After the meeting, the architect presses Meeting held
(from the meeting's start time); the confirmation is saved in its own record, and the consultation
keeps its status accepted.

## The consultation meeting and its cost
id: consultation-meeting
source: Build Smart app design (The consultation meeting and its cost); Terms and Conditions, sections 3 and 4; the project owner
questions: Is the consultation free? | Consultation ki fees kitni hai? | Is the meeting online or in person? | Is it a video call?

The consultation is a physical, in-person meeting with the architect. Each architect decides
their own consultation fee. It is to be paid on spot: the homeowner pays it directly to the
architect at the meeting, because Build Smart has no payment inside the app. Build Smart's records
do not hold the amount, so the homeowner asks the architect about it. When the architect accepts a
booking, the homeowner gets a notification.

## When hiring opens (the Hire Now rule)
id: hire-unlock
source: Build Smart app design (When hiring opens); Terms and Conditions, section 3; assistant rule 5
questions: When can I hire an architect? | Hire Now button kyun band hai? | Why is hiring locked for me?

Build Smart's terms list three steps before an architect is hired: a consultation booked, a
physical, in-person meeting held, and the service agreement accepted by both sides. Hire Now, the
step that sends the hire request, stays locked until the first two are done: the architect accepted
the consultation and the architect confirmed that the meeting was held. The homeowner sends the
request here in the chat: with Hire an architect on the first page, or in their own words. Only the
architect's own confirmation opens hiring: the architect presses Meeting held on the architect side,
from the meeting's start time, and the confirmation is saved with the consultation, who confirmed
and when. The homeowner's word never opens it, and neither does a date that has passed. A notice for
the homeowner is saved when the architect confirms; they see it in their Updates list and at the top
of the chat. The agreement, the third step, comes after the architect accepts the hire request. When
hiring is locked, the assistant explains which condition is missing and the next step: wait for the
architect to accept, wait for the architect to confirm the meeting, or book a consultation first.

## Can I hire an architect from another city?
id: other-city
source: The project owner (confirmed after the class demo review of December 2026); assistant rule 5
questions: Can I hire an architect from another city? | Dusre sheher ke architect ko hire kar sakta hoon? | My plot is in Karachi but the architect is in Peshawar | When will you have architects in my city? | Which cities have architects? | Mere sheher mein architects kab aayenge? | Kya aur shehron ke architects bhi shamil honge?

Yes. A homeowner can hire an architect from another city. The hiring rule is the same for every
architect: the architect accepted the consultation and confirmed that the meeting was held. Design
work can be done remotely, so the architect's city does not stop a hire. Site visits need travel
to the project, so travel and fees are agreed with the architect at the consultation, before the
agreement. The confirmation card shows the architect's city, so the homeowner sees it before
saying yes. The architect's city is not the project's city: the agreement names the project city
only when it is known, and otherwise says that it is to be confirmed.

For now the architects on Build Smart are in a few cities only; the search for architects shows
which ones. Architects from more cities of Pakistan and from other countries join step by step. No
date is fixed for any city, so the assistant names none. Until then a homeowner in any city can hire
an architect from another city.

## Sending a hire request
id: hire-request
source: Build Smart app design (Sending a hire request); assistant tool hiring (action send_request)
questions: How do I send a hire request? | Hire request mein kya likhna hai? | How long can the project note be?

A hire request carries a short project note of up to 200 characters about what the homeowner
needs. It goes to the architect, who sees the homeowner's details and the note, and accepts or
rejects it. A new hire request to the same architect can be sent only when every earlier one was
rejected, or its project is complete. While one is pending, or after one was accepted (the
agreement is coming, an agreement is waiting or was rejected, or the project is active), the
assistant explains the next step instead. The rate stays negotiable; the final cost is written
later in the agreement.

## The agreement the architect sends
id: agreement-prepare
source: Build Smart app design (The agreement the architect sends); the architect side (architect.py)
questions: What is in the agreement? | What does the architect put in the agreement? | Agreement kab milega? | Who writes the contract?

After the architect accepts the hire request, the architect prepares the agreement: the contract
PDF, the project title, the final cost in PKR, the timeline in months and an optional note on
the terms. On the architect side the final cost must be from 10,000 to 100,000,000 PKR, the
timeline from 1 to 36 months, the note up to 450 characters, and an own PDF up to 10 MB. The
homeowner then gets the agreement to review.

## Reviewing and deciding on the agreement
id: agreement-decide
source: Build Smart app design (Reviewing and deciding on the agreement); assistant rules 28 and 29
questions: How do I accept the agreement? | Agreement accept kaise karun? | Can I download the contract?

The homeowner reads the agreement before deciding: the contract PDF (which can be downloaded),
the final cost, the timeline and the terms. The decision is the homeowner's own: accept or
reject (accepting it is the same as signing the agreement). The assistant records it only after it has
shown the agreement in an earlier message
and the homeowner clearly says accept or reject in their own words. A question such as "should I
accept?" is not a decision.

## Negotiating the final cost
id: agreement-negotiation
source: Assistant rules 22 and 30; the standard agreement, section 6
questions: Can I negotiate the price in the agreement? | Final cost kam ho sakti hai? | Is the agreement price fixed?

Until the homeowner accepts the agreement, the final cost can be negotiated by talking to the
architect directly. Once the homeowner accepts it, the cost is final and no longer negotiable. Only
extra work can cost more later: the standard agreement of Build Smart says in section 6 that the
architect does extra work, such as a change to a stage that was approved already, only after the
homeowner agrees in writing to the extra fee.

## After accepting the agreement
id: agreement-accepted
source: Build Smart app design (After accepting the agreement)
questions: What happens after I accept the agreement? | Agreement accept karne ke baad kya hota hai? | When does the project begin?

Accepting the agreement starts the project: Build Smart makes a project record for the homeowner
and the architect, and the architect gets a notification. From then on, site visit requests,
site visit reports and the architect's drawings are open for that project. A project only begins
from an accepted agreement.

## Rejecting the agreement
id: agreement-rejected
source: Assistant tool hiring (action decide); Build Smart app design (Rejecting the agreement)
questions: What if I reject the agreement? | Agreement reject karun to kya hoga? | Can I get a new agreement?

When the homeowner rejects the agreement, no project begins and the architect gets a
notification. A decision on an agreement cannot be changed in the assistant afterwards. The
homeowner can talk to the architect directly about a new agreement.

## The project
id: project
source: Build Smart app design (The project)
questions: Where can I see my project? | Mera project kahan dikhega? | What does the project page show?

Each project shows its details: its title, the architect and the homeowner, the agreed final
cost, its status and the day it began. The homeowner finds the steps of the project on the left,
under Your project, and the drawings on the Drawings page. Site visits and their reports are asked
for here in the chat. The assistant shows a homeowner's projects when they ask about their requests.

## The architect's drawings
id: drawings
source: The agreement (sections 3, 5 and 6); the Drawings page of the app
questions: When do I get the drawings of my house? | Ghar ka naqsha kab milega? | How do I approve a drawing or ask for changes? | Naqshe mein tabdeeli kaise karwaun?

After the agreement is accepted, the architect sends the drawings (the plans of the house, in
Urdu the naqsha) as PDFs in four stages: 1 Concept, 2 Plans and 3D, 3 For the authority, 4 For
the builder. The homeowner can ask the architect for the drawing in the chat, and finds
everything on the Drawings page, to open and to download. They approve a drawing or say in their
own words what should change. The architect answers each change and sends the next version; old
versions stay. The next stage opens only after the approval. The agreement asks for an answer
within 7 days, but silence never counts as an approval. Changing a stage that was approved
already can cost extra (agreement, section 6). A builder needs the drawings of stage 4. The
assistant does not check a drawing itself.

## When an architect does not answer
id: no-reply
source: The code (tools.py, booking a consultation; reminders.py); the project owner
questions: What if my architect does not reply? | Architect jawab nahi de raha, ab kya karun? | Can I ask another architect while I wait for an answer? | My architect does not answer, can I take another one? | How long do I wait for the architect's answer?

A request stays waiting until the architect answers it, and the assistant cannot make an architect
answer. The Build Smart team sees every request that waits too long and can remind the architect.
While a consultation request waits, the homeowner can ask other architects for a consultation too.
When the time of a consultation has passed without an answer, the homeowner can ask for a new time.
In a running project only the project's own architect answers a site visit request; changing the
architect of a running project has a rule of its own.

## Changing the architect of a running project
id: change-architect
source: The code (no such step exists); the standard agreement, section 10
questions: Can I change my architect in the middle of the project? | Project ke darmiyan architect kaise badlun? | My architect has left the city, who looks after my project now? | Architect sheher chhor kar chala gaya, ab kya karun?

Build Smart has no step to change the architect of a running project, and the assistant cannot
end a project. The homeowner first talks to the architect, also when the architect has moved
away. How an agreement ends is written in the agreement itself. The standard agreement of Build
Smart says in section 10 that the homeowner may end it at any time with 14 days' written notice,
and pays for the work done until then. After that the homeowner can look for another architect
and start with a consultation.

## Finishing a project
id: project-complete
source: The project owner (how a project ends); the pages of this app
questions: How do I close my project when the work is done? | Project complete kaise mark karun? | What happens at the end of a project?

Build Smart's rule for the end of a project: when the work is finished, the homeowner marks the
project as complete. The architect then gets a request to confirm that the project is complete, and
accepts it when it is. After that the homeowner rates the architect. This version of the app has no
button for these steps yet, and the assistant cannot mark a project complete. Until then the
project stays active, and the homeowner and the architect agree directly that the work is finished.

## Talking to your architect
id: chat
source: Build Smart AI Assistant (Talking to your architect)
questions: How do I talk to the architect? | Architect se baat kaise karun? | Is there a chat in the app? | When can I open a chat with my architect?

This app has no chat. Talk to your architect directly, for example at the consultation meeting or
during a site visit. The assistant does not send messages to architects. Architects see your
consultation, hire and site visit requests on their side and answer them there.

## Contact details and privacy
id: privacy
source: Assistant rule 24; the code (accounts.py, access.py); Terms and Conditions, section 7
questions: Can I get the architect's phone number? | Architect ka number de do | Is my data safe?

The assistant never shares an architect's phone number, email address or website. The homeowner
talks to the architect directly, for example at the consultation meeting. Build Smart says it handles
personal information securely, under its Privacy Policy. Everybody logs in with their own account, and
a password is never kept as it is, only as a hash. Each role (homeowner, architect, admin) sees only
its own screens and its own records, and the code checks this at every step.

## Who can read your chat
id: chat-privacy
source: The code (chat_store.py, guard_rails.py, learning.py)
questions: Who can read my chat? | Meri chat ya baat cheet kaun parh ya dekh sakta hai? | Is this conversation private? | Do you save my messages?

Only the account that made a chat can open it again, after a login. An architect never sees the
chat: they see the requests the homeowner sends, and the words written in them, such as the
message of a booking. The app deletes a chat 7 days after its last message, or at once when the
homeowner presses Delete this chat in the Account menu, or writes "forget me" in the chat. The
messages go to Gemini, the AI from Google that writes the
replies; phone numbers, CNIC numbers and card numbers are hidden before that. When the homeowner
presses thumbs up or thumbs down, or when the app had to correct a reply, that message and its
reply are also kept for the Build Smart team, to make the assistant better.

## Conduct, reporting a problem, and blocked accounts
id: conduct
source: Terms and Conditions, section 5; the code (conduct.py)
questions: What happens if an architect is rude? | How do I report an architect? | Architect ne badtameezi ki, shikayat kaise karun? | Account suspend kyun hota hai? | Can my account be blocked?

Everyone on Build Smart must stay professional. Misuse of the platform, such as abusive
language, spam or misleading information, can lead to account restrictions or termination. A
homeowner or an architect who wants to complain about somebody's behaviour presses Report a
problem, under Account in the menu on the left, and writes who it is about and what happened. Only
the Build Smart team reads it, and the other person is not told who wrote it. The team looks at the
records, and can give a warning or block (suspend) the account. The person who reported reads the
answer under Updates. With a blocked account nobody can log in, and a blocked architect is not in
the search. The assistant cannot send a report itself, and it cannot warn or block anybody.

## Who can request a site visit
id: site-visit-who
source: Build Smart app design (Who can request a site visit); assistant rule 31
questions: Can I request a site visit? | Site visit kab request kar sakta hun? | Can any architect come to my site?

Only a homeowner who has an active project can ask for a site visit; an active project means
they accepted the architect's agreement. The visit is requested from their own project architect, who checks the
construction on site. Before the agreement is accepted there is no project and no site visit.

## Site visit request details and limits
id: site-visit-details
source: Build Smart app design (Site visit request details and limits); assistant rule 31; tool site_visit (action request)
questions: What do I need to request a site visit? | Site visit kitne ghante ki ho sakti hai? | At what times can a site visit happen?

A site visit request needs a date, a start time, how many hours it takes, and what the architect
should check, in the homeowner's own words (up to 200 characters), with optional notes. When nobody
has said what to check, the assistant asks. Visits run between 9:00 AM and 6:00 PM, last from 1 to 4
hours in half hours, and must be at least one day ahead. The architect must be free then: no other
site visit and no booked consultation at the same time. When the architect is busy at the asked time,
the assistant says so at once and names free times nearby, so only a possible time is sent.

## Site visit cost
id: site-visit-cost
source: Assistant rule 31
questions: Do site visits cost extra? | Site visit ki fees kitni hai? | Is a site visit free?

Site visits by the homeowner's own project architect are included in the project cost: there is
no extra fee, so the homeowner pays nothing extra.

## How the architect answers a site visit request
id: site-visit-approval
source: Build Smart app design (How the architect answers a site visit request); assistant version 7
questions: How does the architect approve a site visit? | Architect ko kaise pata chalega? | Will the architect get an email?

The architect gets the site visit request in the app and also by email. The email has approve
and reject buttons that open a confirm page; each link works once and ends after 48 hours, and
the first answer, in the app or by email, is the one that counts. The architect can give a
reason when rejecting, or suggest a different time in the app. An architect cannot approve a visit whose
date has passed, or one that clashes with another approved visit. The homeowner gets a notification
with the answer. A request with no reply stays waiting until the architect answers.

## Another time for a meeting or a site visit
id: site-visit-other-time
source: Build Smart app design (Site visit request details and limits; Another time for a meeting or a visit); tools consultation and site_visit (actions another_time, keep_time, accept_time, cancel_request)
questions: Can I change the time of my meeting? | Can you reschedule my consultation? | Main us din nahi aa sakta, ab kya karun? | Can the time of my site visit be changed? | What if the architect suggests a different time for the visit? | Architect ne visit ke liye doosra waqt diya hai, ab kya karun?

A homeowner who cannot come to a consultation or a site visit can ask for another time: in the chat in
their own words, or with the button Change the time under their list and on the Status page. Only a time at
which the architect is free can be asked for. When the architect has accepted the old time already, it stays
until the architect agrees: the architect accepts the new time or keeps the old one, and the homeowner gets
an update. Until then the new time is kept free. When the architect has not answered the request yet, the
request simply moves to the new time, and the architect answers that one. A homeowner can ask for another
time at most three times for one meeting or one visit, and can withdraw the wish while it waits. A new time
for a consultation can be up to 30 days ahead; for a site visit it is from tomorrow on, between 9 AM and
6 PM. A meeting that was held and a visit that has its report cannot be moved any more. Only the architect
decides about the new time, not the admin and not the assistant. Build Smart asks no fee for it.

The architect of the project can also answer a site visit request with a different day and time that is free
in their own calendar, and a short note. The homeowner then has three answers, with the buttons in
the chat or in words: accept this time, give another date, or cancel the request. Until then nothing
is fixed, and the architect's calendar keeps that time free for the visit. When the homeowner accepts,
the visit is fixed at once. A new date goes to the architect again, who can approve it, reject it or
suggest a different time. The architect can also give a new date for a visit that is approved already, and
the homeowner has the same three answers then. The architect can suggest a time at most three times for one
visit. A suggested time that has passed cannot be accepted any more, but the homeowner can give a new date.

## If the architect rejects a site visit
id: site-visit-rejected
source: Assistant rule 34
questions: My site visit was rejected, what now? | Architect ne visit mana kar di | What can I do if the architect says no?

The homeowner can ask their own architect for another time. The architect's reason, when one is
given, is in the notification.

## What a site visit report contains
id: report-contents
source: Build Smart app design (What a site visit report contains); the app's report PDF
questions: What is in a site visit report? | Report mein kya hota hai? | Does the report have photos?

A site visit report has the report type (Site Visit, Progress Inspection or Quality Assessment),
the inspection date, how much of the work is completed (a percentage), the construction phase,
the architect's observations and notes (up to 450 characters), what to do next when the architect
writes it, and up to 6 site photos. The phase
is one of: Site preparation, Foundation, Plinth, Structural Work, Roofing Work, Brickwork,
Plumbing and Electrical, Finishing, Handover. The report comes as a PDF titled "Site Inspection
Report" that the homeowner can open, download and share.

## When the report comes
id: report-when
source: Build Smart app design (When the report comes); assistant rule 32
questions: When will I get the report? | Report kab aayegi? | Where can I see the site visit report?

The architect writes the report for an approved visit after being at the site, and gives the day of
the visit in it; it can be another day than the planned one. Each visit has one report. The architect
can keep a draft first, looks at the finished PDF and then sends it. Nobody else sees a draft. The
homeowner gets a notification when the report is sent, and can open it from there or ask the
assistant for it, look at the PDF in the app and download it. The assistant repeats only what the
report says; when something was not checked, it says the report does not mention it.

## Notifications
id: notifications
source: Build Smart app design (Notifications); assistant tools and architect side
questions: Will I get a notification? | Mujhe kaise pata chalega? | Who gets told when something changes?

Build Smart sends notifications so both sides stay up to date, in both directions. Every action
between a homeowner and an architect that changes a record gives the other person a new notice, and
the person who acted gets a "done" line in their own list, already read, so both keep the same
record. The homeowner is told when the architect answers a consultation, confirms the meeting,
answers a hire request or a site visit request, suggests another time for a visit, answers a wish for another time, sends an agreement,
a site visit report or a drawing, or names the day a drawing comes. The architect is told when a
homeowner books a consultation, sends a hire request, opens or decides an agreement, requests a site
visit, asks for another time or withdraws that wish, answers a suggested time, asks for a drawing or for changes in it, or approves it. The homeowner sees notices in the Updates list in the
sidebar and, when they log in, as New updates at the top of the chat. The architect sees them in
the Notifications box at the top of the architect side. While a person is logged in, a new notice
also shows as a toast, once. A notice is marked as read when the person presses Open on it, does
what it asks for, or presses Mark all as read. Each person sees only their own notices. No email or text message is sent for them (the
architect still gets the email for a site visit request).

## Status words
id: status-words
source: Assistant tools consultation, hiring and site_visit (action list)
questions: What does pending mean? | Pending ka kya matlab hai? | What do the statuses mean?

Pending means waiting for the architect's answer. Accepted or approved means the architect said
yes, and rejected means the architect said no. Held is not a status of the consultation: it means
the architect confirmed that the meeting took place (Meeting held). The confirmation is saved in
its own record and the consultation stays accepted. Only then can the homeowner send a hire
request. A meeting or a visit for which the homeowner asked for another time keeps its status and its time until
the architect agrees. An agreement can be waiting for the homeowner to accept or reject, accepted, or rejected. An active project is in progress, and a completed
project is one the homeowner marked complete and the architect confirmed. A done site visit has
its report. A suggested site visit has another time from the architect that waits for the homeowner's
answer, and a cancelled one was called off by the homeowner.

## Advice the assistant does not give
id: advice-limits
source: Assistant rule 6
questions: Is my foundation strong enough? | Kitna sariya lagega? | How much will the construction cost? | There is a big crack in my wall, is it dangerous?

The assistant does not give structural, construction or building cost advice, such as how much
steel or cement to use, which brand or material to buy, or whether a design is safe. Those
questions belong to the architect, at the consultation or during the project. When something
looks dangerous, such as a big crack in a wall, the homeowner stays away from it and asks an
engineer or an architect to look at it on site soon. The only number the assistant works out is
the design fee estimate from an architect's rate and the area.

## What Build Smart does not cover
id: out-of-scope
source: Build Smart app design (What Build Smart does not cover)
questions: Can you find me a contractor? | Thekedar mil sakta hai? | Do you make construction budgets?

Build Smart is for finding, hiring and working with architects. It does not find or hire
contractors, make construction budgets, or manage day-to-day site tasks and resources.

## The admin panel
id: admin
source: Build Smart app design (The admin panel); the project owner
questions: What does the admin do? | Admin kya karta hai? | Can the admin approve my booking?

The admin panel is the third side of this app, with a login of its own. It shows the overall
numbers, what waits for whom, the users and the projects. Admins do not take part in the decisions
between homeowners and architects: bookings, hiring, agreements and site visits are decided by the
homeowner and the architect. An admin approves a new architect who signed up, before homeowners can
find them. An admin also reads the problems that homeowners and architects report, and can give a
warning to somebody who goes against Build Smart's rules or policy, or suspend (block) the account.

## Content and ownership
id: content-ownership
source: Terms and Conditions, section 6
questions: Can I use a design from a portfolio? | Kya main portfolio ki design copy kar sakta hun? | Who owns the pictures in the app?

All content in the Build Smart app, including visuals, text and branding, belongs to Build Smart
or its partners. Using or sharing it without permission is not allowed.

## The terms of use
id: terms
source: Terms and Conditions (the introduction and section 8)
questions: What are Build Smart's terms and conditions? | Terms and conditions kya hain? | Do I have to agree to the terms?

The Terms and Conditions are Build Smart's rules for using the platform, and using the app means
agreeing to them. They cover who can sign up, how the platform is used, the hiring steps, payments, conduct, content ownership and
privacy. The terms can be updated over time, and continuing to use the platform means agreeing
to the latest version.

## Asking before acting
id: confirm-and-truth
source: Assistant rules 1, 16 and 17; the screen's "asks before acting" step
questions: Did my booking go through? | Kya meri request chali gayi? | Will you book without asking me?

On the Build Smart screen, the assistant says exactly what it will do (the names, the architect,
the date and the time) and asks the homeowner to confirm before it sends a consultation request,
a hire request or a site visit request. It says a request went through only when Build Smart's
records were really written. To check a request later, it reads the homeowner's records and gives
the current status.
