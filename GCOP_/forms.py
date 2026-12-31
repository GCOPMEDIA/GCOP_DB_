from django import forms

positions = []

group_choices = [
    ("20", "Good Samaritan"),
    ("19", "Harvest Committee"),
    ("18", "Peace Group"),
    ("17", "Church Committee"),
    ("16", "Men's Fellowship"),
    ("12", "Clergy"),
    ("13", "Elder"),
    ("14", "Worker"),
    ("15", "Media"),
    ("11", "Youth Ministry"),
    ("2", "Women's Fellowship"),
    ("3", "Church Choir"),
    ("4", "Band"),
    ("5", "Ushers"),
    ("6", "Tambourine"),
    ("7", "Prayer"),
    ("8", "Children Ministry"),
    ("9", "Singing Band"),
    ("10", "Mercy Ladies"),
    ("1", "Lyric Group"),
    ("21", "Protocol"),
    ("22", "Welfare"),
]
gender_choices = [("male", "Male"), ("female", "Female")]
married_status = [
    ("married", "Married"),
    ("divorced", "Divorced"),
    ("single", "Single"),
    ("widowed", "Widowed"),
]
yes_or_no = [(True, "Yes"), (False, "No")]
church_branches = [
    ("Mercy Temple", "Mercy Temple"),
    ("Shalom Temple", "Shalom Temple"),
    ("Great is Jehovah", "Great is Jehovah"),
    ("Christ the King", "Christ the King"),
    ("Nhyira Temple", "Nhyira Temple"),
    ("USA", "USA"),
    ("CANADA", "CANADA"),
]
relation = [
    ("mother", "Mother"),
    ("father", "Father"),
    ("child", "Child"),
    ("sibling", "Sibling"),
    ("aunty", "Aunty"),
    ("uncle", "Uncle"),
    ("cousin", "Cousin"),
    ("niece", "Niece"),
    ("nephew", "Nephew"),
    ("grandparent", "GrandParent"),
]
parents = [
    ("Both", "Yes, both"),
    ("Only Father", "Only my father"),
    ("Only Mother", "Only my mother"),
    ("None", "No, neither"),
]


class UserDetailsForm(forms.Form):
    first_name = forms.CharField(max_length=100, label="Surname")
    other_name = forms.CharField(max_length=100, label="Other names")
    date_of_birth = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}), label="Date of birth"
    )
    phone = forms.CharField(max_length=15, label="Phone number", required=False)
    emergency = forms.CharField(
        max_length=15, label="Emergency contact number", required=False
    )
    occupation = forms.CharField(max_length=100, label="Occupation", required=False)
    nxt_of_kin = forms.CharField(
        max_length=100, label="Next of kin", required=False
    )
    address = forms.CharField(max_length=100, label="Ghana Post address")
    place_of_residence = forms.CharField(
        max_length=200, label="Place of residence", required=False
    )
    hometown = forms.CharField(max_length=100, label="Hometown")
    gender = forms.ChoiceField(
        choices=gender_choices, widget=forms.Select, label="Gender"
    )
    baptism = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Have you been baptized?"
    )
    baptist_at_gcop = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Were you baptized at GCOP?"
    )
    history = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}), label="Brief history"
    )


class FurtherQuestionsForm(forms.Form):
    marital_status = forms.ChoiceField(
        choices=married_status, widget=forms.Select, label="Marital status"
    )
    number_of_children = forms.IntegerField(
        label="Number of children", min_value=0, max_value=20, initial=0
    )
    number_of_survivors = forms.IntegerField(
        label="Number of close relatives", min_value=0, max_value=20, initial=0
    )
    parent_status = forms.ChoiceField(
        label="Are your parents alive?", choices=parents
    )
    date_joined = forms.DateField(
        label="When did you join GCOP?",
        required=False,
        help_text="If you only know the year, choose 1 January of that year.",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    welfare_card_number = forms.CharField(
        max_length=200, label="Welfare card number", required=False
    )
    tithe_card_number = forms.CharField(
        max_length=200, label="Tithe and dues card number", required=False
    )
    church_branch = forms.ChoiceField(
        choices=church_branches, widget=forms.Select, label="Church branch"
    )
    group_name = forms.MultipleChoiceField(
        choices=group_choices,
        widget=forms.CheckboxSelectMultiple,
        label="Groups joined",
    )
    position = forms.CharField(max_length=250, label="Position held")

    def __init__(self, *args, branches=None, **kwargs):
        super().__init__(*args, **kwargs)
        if branches is not None:  # people who look after one branch register for that branch
            self.fields["church_branch"].choices = [
                (b.branch_name, b.branch_name)
                for b in Branches.objects.filter(pk__in=branches).order_by("branch_name")
            ]


class NextForm(forms.Form):
    child_first_name = forms.CharField(max_length=250, label="Child's surname")
    child_other_name = forms.CharField(max_length=250, label="Child's other names")
    child_phone_number = forms.CharField(
        max_length=15, label="Child's phone number", required=False
    )
    child_is_member = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Is your child a member of GCOP?"
    )


class FatherForm(forms.Form):
    father_first_name = forms.CharField(max_length=250, label="Father's surname")
    father_other_name = forms.CharField(max_length=250, label="Father's other names")
    father_phone_number = forms.CharField(
        max_length=15, label="Father's phone number", required=False
    )
    father_is_member = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Is your father a member of GCOP?"
    )


class MotherForm(forms.Form):
    mother_first_name = forms.CharField(max_length=250, label="Mother's surname")
    mother_other_name = forms.CharField(max_length=250, label="Mother's other names")
    mother_phone_number = forms.CharField(
        max_length=15, label="Mother's phone number", required=False
    )
    mother_is_member = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Is your mother a member of GCOP?"
    )


class SurvivorForm(forms.Form):
    survivor_first_name = forms.CharField(max_length=250, label="Relative's surname")
    survivor_other_name = forms.CharField(
        max_length=250, label="Relative's other names"
    )
    survivor_phone_number = forms.CharField(
        max_length=15, label="Relative's phone number", required=False
    )
    survivor_relation = forms.ChoiceField(
        choices=relation, widget=forms.Select, label="Relationship with relative"
    )
    survivor_is_member = forms.ChoiceField(
        choices=yes_or_no,
        widget=forms.Select,
        label="Is your relative a member of GCOP?",
    )


class SpouseForm(forms.Form):
    spouse_first_name = forms.CharField(max_length=250, label="Spouse's surname")
    spouse_other_name = forms.CharField(max_length=250, label="Spouse's other names")
    spouse_phone_number = forms.CharField(max_length=15, label="Spouse's phone number")
    spouse_is_member = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Is your spouse a member of GCOP?"
    )


from django import forms
from django.core.files.uploadedfile import UploadedFile
from PIL import Image
from django.utils import timezone
from .models import Branches, Groups, Joinedgroups, Member, Relations


class DeathCheck:
    """For forms with is_deceased and date_of_death: the two must agree. The date may be left out."""

    def clean(self):
        data = super().clean()
        died, born = data.get("date_of_death"), data.get("date_of_birth")
        if died and "is_deceased" in data and not data["is_deceased"]:
            self.add_error("date_of_death", "Choose Yes under “Deceased?” as well, or clear this date.")
        elif died and died > timezone.localdate():
            self.add_error("date_of_death", "This date is in the future.")
        elif died and born and died < born:
            self.add_error("date_of_death", "This is before the date of birth.")
        return data


def deceased_field(**kwargs):
    return forms.TypedChoiceField(
        label="Deceased?", required=False, choices=[(False, "No"), (True, "Yes")],
        coerce=lambda value: str(value) == "True", empty_value=False, **kwargs)


def date_of_death_field(**kwargs):
    return forms.DateField(
        label="Date of death", required=False, help_text="Leave this empty if the date is not known.",
        widget=forms.DateInput(attrs={"type": "date"}), **kwargs)


class MemberImageUploadForm(forms.ModelForm):
    """Checks the photo before it is sent to Cloudinary. ID cards need width >= height."""

    class Meta:
        model = Member
        fields = ["member_image"]
        labels = {"member_image": "Photo"}
        help_texts = {
            "member_image": "Use a landscape (wide) or square photo. Portrait (tall) photos don't fit the ID card."
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Naming the types also makes iPhones send JPEG instead of HEIC
        if "member_image" in self.fields:  # hidden from view-only admins
            self.fields["member_image"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp"

    def clean_member_image(self):
        photo = self.cleaned_data["member_image"]
        if not isinstance(photo, UploadedFile):
            return photo  # nothing new was chosen
        try:
            photo.seek(0)
            with Image.open(photo, formats=["JPEG", "PNG", "WEBP"]) as image:
                width, height = image.size
                turned = image.getexif().get(0x0112) in (5, 6, 7, 8)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise forms.ValidationError("This file can't be read as a photo. Please use a JPG, PNG or WebP photo.")
        if turned:  # phones often save a tall photo sideways with a "turn me" note
            width, height = height, width
        if width < height:
            raise forms.ValidationError(
                "This photo is portrait (taller than it is wide). Please upload a landscape or square photo."
            )
        return photo


from django import forms


class MemberSearchForm(forms.Form):
    f_name = forms.CharField(label="Surname", max_length=100, required=False)
    l_name = forms.CharField(label="Other names", max_length=100, required=False)
    phone_num = forms.CharField(label="Phone number", max_length=15, required=False)


class EditMemberForm(DeathCheck, forms.ModelForm):
    """ModelForm for editing Member instances in the admin UI.

    Uses the Member model fields we commonly update in the app.
    """

    is_deceased = deceased_field()
    date_of_death = date_of_death_field()

    class Meta:
        model = Member
        fields = [
            "f_name",
            "l_name",
            "date_of_birth",
            "phone_number",
            "emergency_num",
            "occupation",
            "nxt_of_kin",
            "address",
            "place_of_residence",
            "hometown",
            "gender",
            "baptism_status",
            "baptist_at_gcop",
            "history",
            "marital_status",
            "welfare_card_num",
            "tithe_card_num",
            "date_joined",
            "church_branch",
            "is_deceased",
            "date_of_death",
        ]  # every field here must be shown on the page, or saving erases it
        labels = {
            "f_name": "Surname",
            "l_name": "Other names",
            "date_of_birth": "Date of birth",
            "phone_number": "Phone number",
            "emergency_num": "Emergency contact number",
            "nxt_of_kin": "Next of kin",
            "address": "Ghana Post address",
            "place_of_residence": "Place of residence",
            "baptism_status": "Baptized?",
            "baptist_at_gcop": "Baptized at GCOP?",
            "history": "Brief history",
            "marital_status": "Marital status",
            "welfare_card_num": "Welfare card number",
            "tithe_card_num": "Tithe and dues card number",
            "date_joined": "Date joined GCOP",
            "church_branch": "Church branch",
        }
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "date_joined": forms.DateInput(attrs={"type": "date"}),
            "history": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, branches=None, **kwargs):
        super().__init__(*args, **kwargs)
        for name, choices in (("gender", gender_choices), ("marital_status", married_status)):
            choices = [("", "Not recorded")] + choices
            current = getattr(self.instance, name)
            if current and current not in dict(choices):
                choices.append((current, current))  # keep older values as they are
            self.fields[name].widget = forms.Select(choices=choices)
        self.fields["church_branch"].label_from_instance = lambda b: b.branch_name
        self.fields["church_branch"].empty_label = "Not recorded"
        if branches is not None:  # people who look after one branch can't move members out of it
            field = self.fields["church_branch"]
            field.queryset = field.queryset.filter(pk__in=branches)
            field.required, field.empty_label = True, None


class EditGroupsForm(forms.Form):
    """Every group a member belongs to. Only adds and removes what changed."""

    groups = forms.MultipleChoiceField(
        label="Groups joined", required=False, widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, *args, member, initial=None, **kwargs):
        self.member = member
        current = Joinedgroups.objects.filter(member=member, group__isnull=False)
        self.current = {str(g) for g in current.values_list("group_id", flat=True)}
        super().__init__(*args, initial={"groups": sorted(self.current), **(initial or {})}, **kwargs)
        self.fields["groups"].choices = [
            (str(g.group_id), g.group_name) for g in Groups.objects.order_by("group_name")
        ]

    def save(self):
        chosen = set(self.cleaned_data["groups"])
        rows = Joinedgroups.objects.filter(member=self.member)
        rows.filter(group_id__in=self.current - chosen).delete()
        Joinedgroups.objects.bulk_create(
            Joinedgroups(member=self.member, group_id=int(g)) for g in sorted(chosen - self.current)
        )


class RelativeForm(DeathCheck, forms.ModelForm):
    """Records whether one of a member's relatives has died.

    The page also sends back what it first showed, so only what this person
    changed is saved, and never over someone else's newer change.
    """

    is_deceased = deceased_field(show_hidden_initial=True)
    date_of_death = date_of_death_field(show_hidden_initial=True)

    class Meta:
        model = Relations
        fields = ["is_deceased", "date_of_death"]


class ChildForm(forms.Form):
    """Form for adding a child to a member."""
    child_first_name = forms.CharField(max_length=250, label="Child's surname", required=True)
    child_other_name = forms.CharField(max_length=250, label="Child's other names", required=True)
    child_phone_number = forms.CharField(max_length=15, label="Child's phone number", required=False)
    child_is_member = forms.ChoiceField(
        choices=yes_or_no, widget=forms.Select, label="Is your child a member of GCOP?"
    )


# class EditMemberForm(forms.ModelForm):
#     class Meta:
#         model = Member
#         fields = [
#             'first_name',
#             'other_name',
#             'date_of_birth',
#             'phone',
#             'emergency',
#             'occupation',
#             'nxt_of_kin',
#             'address',
#             'place_of_residence',
#             'hometown',
#             'gender',
#             'baptism',
#             'baptist_at_gcop',
#             'history',
#         ]
#         widgets = {
#             'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
#         }
#     labels = {
#         'first_name': 'Surname',
#         'other_name': 'Other Names',
#         'date_of_birth': 'Date of Birth',
#         'phone': 'Phone Number',
#         'emergency': 'Emergency Contact',
#         'occupation': 'Occupation',
#         'nxt_of_kin': 'Next of Kin',
#         'address': 'Address',
#         'place_of_residence': 'Place of Residence',
#         'hometown': 'Hometown',
#         'gender': 'Gender',
#         'baptism': 'Baptism',
#         'baptist_at_gcop': 'Baptized at GCOP',
#         'history': 'History',
#     }
