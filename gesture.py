class Gesture:
    def __init__(self,threshold=19,neutral_band=8,tracking_grace=0.):
        self.threshold = threshold
        self.neutral_band = neutral_band
        self.tracking_grace = tracking_grace
        self.last_seen = -10
        self.missing = False
        self.armed = False
        self.direction = 0
        self.count = 0
        self.travel = 0
        self.last = -10
        self.value = None

    def update(self, angle, seconds):
        if angle is None:
            self.missing = True
            if self.travel and seconds-self.last_seen <= self.tracking_grace:
                return 0
            self.armed, self.direction, self.count, self.travel = False, 0, 0, 0
            self.value = None
            return 0
        if self.missing and seconds-self.last_seen > self.tracking_grace:
            self.armed, self.direction, self.count, self.travel = False, 0, 0, 0
            self.value = None
        self.missing = False
        self.last_seen = seconds
        self.value = angle if self.value is None else .60*angle+.40*self.value
        value = self.value
        sign = 1 if value > 0 else -1
        if abs(value)<=self.neutral_band:
            event = self.travel if seconds-self.last>=.28 else 0
            self.armed, self.direction, self.count, self.travel = True, 0, 0, 0
            if event:
                self.last = seconds
            return event
        if self.armed and not self.travel and abs(value)>=self.threshold:
            self.count = self.count+1 if self.direction==sign else 1
            self.direction = sign
            if self.count>=2:
                self.travel = sign
        elif not self.travel:
            self.direction, self.count = 0,0
        return 0
