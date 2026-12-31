// Format date and time for display
function formatDateTime(dateStr) {
    // Ensure the date is parsed with its timezone information
    const date = new Date(dateStr);
    // Force the display in French timezone
    return new Intl.DateTimeFormat('fr-FR', {
        weekday: 'long',
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        timeZone: 'Europe/Paris'
    }).format(date);
}

// Create Google Maps link from location
function createGoogleMapsLink(location) {
    if (!location) return null;
    const encodedLocation = encodeURIComponent(location);
    return `https://www.google.com/maps/search/?api=1&query=${encodedLocation}`;
}

// Escape a value before writing it into HTML
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, character => `&#${character.charCodeAt(0)};`);
}

// Only web addresses can become links
function isWebAddress(url) {
    return /^\s*https?:\/\//i.test(url);
}

// Create community link with proper base URL handling
function createCommunityLink(community) {
    if (!community) return null;
    const baseUrl = getBaseUrl();
    return `${baseUrl}${community}/`;
}

// Get the base URL depending on environment (Docsify vs standard)
function getBaseUrl() {
    if (window.$docsify) {
        const basePath = window.location.pathname.replace(/\/$/, '');
        const baseHash = '#/';
        return `${basePath}${baseHash}`;
    }
    return window.location.pathname.replace(/\/$/, '') + '/';
}

// Format communities array or single community for display
function formatCommunities(extendedProps) {
    if (!extendedProps) return 'N/A';

    // Handle array of communities
    if (extendedProps.communities && Array.isArray(extendedProps.communities)) {
        return extendedProps.communities.map(formatCommunity).join(' & ');
    }

    // Fallback for single community (backward compatibility)
    return formatCommunity(extendedProps.community || 'N/A');
}

function formatCommunity(community) {
    const communityLink = createCommunityLink(community);
    return communityLink 
        ? `<a href="${escapeHtml(communityLink)}">${escapeHtml(community)}</a>`
        : escapeHtml(community ?? '');
}

// Create popover content with event details
function createPopoverContent(event) {
    const mapsLink = createGoogleMapsLink(event.extendedProps.location);
    const location = escapeHtml(event.extendedProps.location || '');

    return `
        <div class="event-details">
            <div class="event-title">${escapeHtml(event.title)}</div>
            <div class="event-info">
                <i class="bi bi-calendar"></i> ${formatDateTime(event.extendedProps.rawDate)}
            </div>
            <div class="event-info">
                <i class="bi bi-people"></i> Community(ies): ${formatCommunities(event.extendedProps)}
            </div>
            <div class="event-info">
                <i class="bi bi-geo-alt"></i> Location: ${
                    mapsLink && location
                    ? `<a href="${mapsLink}" class="location-link" target="_blank">${location}</a>`
                    : location || 'N/A'
                }
            </div>
            ${event.url ? `
                <a href="${escapeHtml(event.url)}" class="event-link" target="_blank">
                    <i class="bi bi-calendar-check"></i> S'inscrire à l'événement
                </a>
            ` : ''}
        </div>
    `;
}

// Get initial view based on screen size
function getInitialView() {
    return window.innerWidth < 768 ? 'listMonth' : 'dayGridMonth';
}

// In the month view, the theme gives an event without a url the plain text color: give it the link colors
function styleEventsWithoutUrl() {
    if (document.getElementById('event-without-url-style')) return;
    const style = document.createElement('style');
    style.id = 'event-without-url-style';
    style.textContent = `
        .fc-theme-bootstrap5 a.fc-daygrid-event.event-without-url:not([href]) { color: var(--theme-color, #42b983); }
        .fc-theme-bootstrap5 a.fc-daygrid-event.event-without-url:not([href]):hover { color: #0a58ca; }
        .event-without-url:focus-visible, .event-without-url a:focus-visible { outline-offset: 1px; }
    `;
    document.head.appendChild(style);
}

// Initialize and load the calendar
function loadCalendar() {
    styleEventsWithoutUrl();
    const calendarEl = document.getElementById('calendar');
    let currentPopover = null;
    
    const calendar = new FullCalendar.Calendar(calendarEl, {
        themeSystem: 'bootstrap5',
        initialView: getInitialView(),
        headerToolbar: {
            left: 'prev,next today',
            center: 'title',
            right: 'dayGridMonth,listMonth'
        },
        locale: 'fr',
        height: 'auto',
        firstDay: 1,
        
        // Add timezone configuration
        timeZone: 'Europe/Paris',
        
        // Handle responsive view changes
        windowResize: function(arg) {
            const newView = window.innerWidth < 768 ? 'listMonth' : 'dayGridMonth';
            calendar.changeView(newView);
        },
        
        // Setup event popovers
        eventDidMount: function(info) {
            const popover = new bootstrap.Popover(info.el, {
                title: escapeHtml(info.event.title),
                content: createPopoverContent(info.event),
                html: true,
                trigger: 'click',
                placement: 'auto',
                container: 'body',
                customClass: 'event-popover'
            });

            info.el.addEventListener('click', function(e) {
                e.preventDefault();
                if (currentPopover && currentPopover !== popover) {
                    currentPopover.hide();
                }
                currentPopover = popover;
            });
        },
        eventClick: function(info) {
            info.jsEvent.preventDefault();
            // Without a url the event is not a link, so Enter makes no click by itself
            if (info.jsEvent.type === 'keydown' && info.jsEvent.key === 'Enter') {
                info.el.click();
            }
        }
    });

    // Close popover when clicking outside
    document.addEventListener('click', function(e) {
        if (currentPopover && !e.target.closest('.fc-event') && !e.target.closest('.popover')) {
            currentPopover.hide();
            currentPopover = null;
        }
    });

    // Load events from JSON file
    fetch('events.json')
        .then(response => response.json())
        .then(events => {
            const formattedEvents = events.map(event => ({
                title: event.title,
                start: event.date,  // FullCalendar will handle timezone conversion
                // No address, or not a web address: no url key at all
                ...(event.url && isWebAddress(event.url) ? { url: event.url } : {}),
                // No address at all: keep the look of a link (fc-event-forced-url underlines it in the list)
                ...(!event.url ? { classNames: ['event-without-url', 'fc-event-forced-url'] } : {}),
                extendedProps: {
                    communities: event.communities || [event.community],
                    location: event.location || '',
                    rawDate: event.date  // Store raw date for popup display
                }
            }));

            calendar.addEventSource({
                events: formattedEvents
            });

            calendar.render();
        })
        .catch(error => {
            console.error('Error fetching events:', error);
            calendarEl.innerHTML = 'Erreur lors du chargement du calendrier';
        });
}