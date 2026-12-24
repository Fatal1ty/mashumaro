---
title: Practical Recipes
group: Guides
---

# Practical Recipes

These patterns combine the lower-level features into common application contracts. Each recipe keeps typed conversion, wire representation, and compatibility policy explicit.

## Camel-case API fields

For a small stable model, declare aliases directly:

```python
from dataclasses import dataclass
from typing import Annotated

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig
from mashumaro.types import Alias


@dataclass
class APIUser(DataClassDictMixin):
    user_id: Annotated[int, Alias("userId")]
    display_name: Annotated[str, Alias("displayName")]

    class Config(BaseConfig):
        serialize_by_alias = True
        allow_deserialization_not_by_alias = True


user = APIUser.from_dict({"userId": 42, "displayName": "Alice"})
assert user.to_dict() == {"userId": 42, "displayName": "Alice"}
```

Mashumaro deliberately uses an explicit alias mapping rather than guessing a naming convention. For a generated model set, create the `Config.aliases` dictionaries in your model-generation layer and snapshot-test them.

## Rename a field without breaking old payloads

Declare the current wire name first, followed by every historical input name.
Enable `allow_deserialization_not_by_alias` when the Python field name should
also remain valid during the migration:

```python
from dataclasses import dataclass
from typing import Annotated

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig
from mashumaro.types import Alias


@dataclass
class Customer(DataClassDictMixin):
    display_name: Annotated[
        str,
        Alias("displayName"),
        Alias("name"),
        Alias("full_name"),
    ]

    class Config(BaseConfig):
        serialize_by_alias = True
        allow_deserialization_not_by_alias = True


assert Customer.from_dict({"name": "Alice"}) == Customer("Alice")
assert Customer.from_dict({"full_name": "Alice"}) == Customer("Alice")
assert Customer.from_dict({"display_name": "Alice"}) == Customer("Alice")
assert Customer("Alice").to_dict() == {"displayName": "Alice"}
```

The first alias is the canonical output name. Later aliases are accepted only
on input, so compatibility can be wider for readers than for writers.

## Give logical types distinct wire contracts

When several values share the same runtime type but have different wire
contracts, give each one a logical type and register its own strategy.
`NewType` gives type checkers the strongest separation, while `Annotated`
adds no wrapper call when values are constructed manually:

```python
from dataclasses import dataclass
from typing import Annotated, NewType

from mashumaro import DataClassDictMixin

SessionID = NewType("SessionID", str)
AccountID = Annotated[str, "AccountID"]
type DeviceID = str  # Python 3.12+


@dataclass
class Context(DataClassDictMixin):
    account_id: AccountID
    session_id: SessionID
    device_id: DeviceID

    class Config:
        serialization_strategy = {
            AccountID: {
                "serialize": lambda value: f"account:{value}",
                "deserialize": lambda value: value.removeprefix("account:"),
            },
            SessionID: {
                "serialize": lambda value: f"session:{value}",
                "deserialize": lambda value: value.removeprefix("session:"),
            },
            DeviceID: {
                "serialize": lambda value: f"device:{value}",
                "deserialize": lambda value: value.removeprefix("device:"),
            },
        }


context = Context(
    account_id="42",
    session_id=SessionID("abc"),
    device_id="mobile",
)
assert context.to_dict() == {
    "account_id": "account:42",
    "session_id": "session:abc",
    "device_id": "device:mobile",
}
assert Context.from_dict(context.to_dict()) == context
```

The `type` statement creates a [`TypeAliasType`](https://docs.python.org/3/library/typing.html#typing.TypeAliasType)
and requires Python 3.12 or newer. On Python 3.10 and 3.11, import
`TypeAliasType` from `typing_extensions` and write
`DeviceID = TypeAliasType("DeviceID", str)` instead. Keep the modern syntax in
a version-specific module when the same source tree must be parsed by older
Python versions.

## Strict public payload, flexible internal model

Use a boundary wrapper with strict keys while keeping reusable nested domain objects permissive:

```python
from dataclasses import dataclass

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig


@dataclass
class Address:
    city: str
    postal_code: str


@dataclass
class CreateUserRequest(DataClassDictMixin):
    name: str
    address: Address

    class Config(BaseConfig):
        forbid_extra_keys = True
```

Strictness on the root catches request typos. Add strict config to nested types too if unknown nested fields must be rejected.

## Partial updates with `TypedDict`

A dataclass describes a constructible object and normally requires fields without defaults. A non-total [`TypedDict`](https://docs.python.org/3/library/typing.html#typing.TypedDict) is a better shape for PATCH-style data:

```python
from typing import TypedDict

from mashumaro.codecs.json import JSONDecoder


class UserPatch(TypedDict, total=False):
    display_name: str
    age: int
    active: bool


decode_patch = JSONDecoder(UserPatch)
patch = decode_patch.decode('{"age": "31"}')

assert patch == {"age": 31}
```

Apply the resulting keys to your domain object in a separate update layer where authorization and business validation live.

## Unix timestamps

```python
from dataclasses import dataclass
from datetime import datetime, timezone

from mashumaro import DataClassDictMixin
from mashumaro.types import SerializationStrategy


class UTCUnixTimestamp(
    SerializationStrategy, use_annotations=True
):
    def serialize(self, value: datetime) -> float:
        if value.tzinfo is None:
            raise ValueError("timezone-aware datetime required")
        return value.timestamp()

    def deserialize(self, value: float) -> datetime:
        return datetime.fromtimestamp(value, tz=timezone.utc)


@dataclass
class Event(DataClassDictMixin):
    at: datetime

    class Config:
        serialization_strategy = {datetime: UTCUnixTimestamp()}
```

Requiring [aware datetimes](https://docs.python.org/3/library/datetime.html#aware-and-naive-objects) avoids machine-local timezone behavior. The strategy uses [`datetime.timestamp()`](https://docs.python.org/3/library/datetime.html#datetime.datetime.timestamp) and [`datetime.fromtimestamp()`](https://docs.python.org/3/library/datetime.html#datetime.datetime.fromtimestamp); document whether fractional seconds are allowed and whether the number is seconds or milliseconds.

## URL-safe Base64 without newlines

```python
import base64
from dataclasses import dataclass

from mashumaro import DataClassDictMixin
from mashumaro.dialect import Dialect


class URLSafeBase64Dialect(Dialect):
    serialization_strategy = {
        bytes: {
            "serialize": lambda value: base64.urlsafe_b64encode(value).decode(
                "ascii"
            ),
            "deserialize": lambda value: base64.urlsafe_b64decode(
                value.encode("ascii")
            ),
        }
    }


@dataclass
class Token(DataClassDictMixin):
    raw: bytes

    class Config:
        dialect = URLSafeBase64Dialect


token = Token(b"\xfb\xff")
assert token.to_dict() == {"raw": "-_8="}
assert Token.from_dict(token.to_dict()) == token
```

This replaces the default Base64 encoder that includes a trailing newline with [`base64.urlsafe_b64encode()`](https://docs.python.org/3/library/base64.html#base64.urlsafe_b64encode) and [`base64.urlsafe_b64decode()`](https://docs.python.org/3/library/base64.html#base64.urlsafe_b64decode).

## Public and internal representations

Use dialects instead of duplicate models when fields are identical but scalar representation differs:

```python
from datetime import date

from mashumaro.dialect import Dialect


class PublicDialect(Dialect):
    serialization_strategy = {
        date: {
            "serialize": date.isoformat,
            "deserialize": date.fromisoformat,
        }
    }
    omit_none = True


class StorageDialect(Dialect):
    serialization_strategy = {
        date: {
            "serialize": date.toordinal,
            "deserialize": date.fromordinal,
        }
    }
    omit_none = False
```

Enable `ADD_DIALECT_SUPPORT` for call-time selection, or construct separate codecs with different `default_dialect` values.

## Context-aware redaction

```python
from dataclasses import dataclass

from mashumaro import DataClassDictMixin
from mashumaro.config import ADD_SERIALIZATION_CONTEXT, BaseConfig


@dataclass
class Account(DataClassDictMixin):
    username: str
    email: str
    api_key: str

    class Config(BaseConfig):
        code_generation_options = [ADD_SERIALIZATION_CONTEXT]

    def __post_serialize__(self, data, context=None):
        audience = (context or {}).get("audience", "internal")
        if audience == "public":
            data.pop("email")
            data.pop("api_key")
        elif audience == "support":
            data["api_key"] = "***"
        return data
```

For a field that must never leave the process, prefer `serialize="omit"`. Context redaction is appropriate only when multiple explicitly tested audiences are a real requirement.

## Versioned event envelopes

Keep protocol versioning separate from variant tagging:

```python
from dataclasses import dataclass
from typing import Annotated, Literal

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig
from mashumaro.types import Discriminator


@dataclass
class UserCreated:
    type: Literal["user.created"] = "user.created"
    user_id: int = 0


@dataclass
class UserDeleted:
    type: Literal["user.deleted"] = "user.deleted"
    user_id: int = 0


Event = Annotated[
    UserCreated | UserDeleted,
    Discriminator(field="type", include_supertypes=True),
]


@dataclass
class Envelope(DataClassDictMixin):
    schema_version: Literal[1]
    event: Event

    class Config(BaseConfig):
        forbid_extra_keys = True
```

The [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal) version selects an envelope migration; the discriminator selects an event class. Keep tag values stable and add a new version when representation meaning changes incompatibly.

## Human-readable JSON with standard library

```python
import json
from functools import partial

pretty_json = partial(
    json.dumps,
    indent=2,
    sort_keys=True,
    ensure_ascii=False,
)

text = model.to_json(encoder=pretty_json)
```

The example binds options with [`functools.partial`](https://docs.python.org/3/library/functools.html#functools.partial) and passes them to [`json.dumps`](https://docs.python.org/3/library/json.html#json.dumps). For codecs:

```python
from mashumaro.codecs.json import JSONEncoder

encoder = JSONEncoder(Model, post_encoder_func=pretty_json)
```

The callable receives Mashumaro's basic form, so normal typed conversion is preserved.

## Combine a format mixin with `SerializableType`

A dataclass can use a format mixin for convenient top-level methods while
implementing [`SerializableType`](#/docs/serializabletype) to define a compact
representation when it is nested in another model:

```python
from dataclasses import dataclass

from mashumaro.mixins.json import DataClassJSONMixin
from mashumaro.types import SerializableType


@dataclass
class Coordinate(
    DataClassJSONMixin, SerializableType, use_annotations=True
):
    x: int
    y: int

    def _serialize(self) -> str:
        return f"{self.x},{self.y}"

    @classmethod
    def _deserialize(cls, value: str) -> "Coordinate":
        x, y = map(int, value.split(","))
        return cls(x, y)


@dataclass
class Place(DataClassJSONMixin):
    name: str
    location: Coordinate


coordinate = Coordinate(10, 20)
place = Place("warehouse", coordinate)

assert coordinate.to_json() == '{"x": 10, "y": 20}'
assert Coordinate.from_json(coordinate.to_json()) == coordinate

assert place.to_json() == (
    '{"name": "warehouse", "location": "10,20"}'
)
assert Place.from_json(place.to_json()) == place
```

The mixin methods serialize `Coordinate` as a top-level dataclass document.
When a `Coordinate` is used as a field, its explicit `SerializableType`
contract wins over ordinary dataclass field packing. This combination is useful
when a reusable type needs standalone format helpers and a stable embedded
representation. If the compact form belongs to only one external API rather
than to the type itself, prefer a serialization strategy or dialect.

## Decimal money as fixed strings

```python
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN

from mashumaro import DataClassDictMixin, field_options
from mashumaro.types import RoundedDecimal


@dataclass
class LineItem(DataClassDictMixin):
    total: Decimal = field(
        metadata=field_options(
            serialization_strategy=RoundedDecimal(
                places=2, rounding=ROUND_HALF_EVEN
            )
        )
    )
```

Rounding at serialization does not mutate the in-memory [`Decimal`](https://docs.python.org/3/library/decimal.html#decimal.Decimal). The [`ROUND_HALF_EVEN`](https://docs.python.org/3/library/decimal.html#decimal.ROUND_HALF_EVEN) mode resolves halfway cases toward the nearest even value. Decide whether deserialized values must already have the same scale and validate that rule separately.

## Codec adapter around an existing parser

If a framework already parses the transport, use a Basic codec:

```python
from mashumaro.codecs.basic import BasicDecoder, BasicEncoder

request_decoder = BasicDecoder(CreateUserRequest)
response_encoder = BasicEncoder(APIUser)

request = request_decoder.decode(framework_request_data)
framework_response_data = response_encoder.encode(response_model)
```

This avoids encoding JSON to text and parsing it again just to reach the typed conversion layer.

## Add support for a custom format

Use a mixin for dataclass methods and codecs for reusable encoders and
decoders that accept any supported type shape. In both cases, Mashumaro
converts between typed objects and basic Python values. The format library
converts those values to and from the wire format.

This example uses Python's [`plistlib`](https://docs.python.org/3/library/plistlib.html)
for property lists.

```python
import plistlib
from dataclasses import dataclass
from typing import TypeVar

from typing_extensions import Self, TypeForm

from mashumaro import DataClassDictMixin
from mashumaro.codecs import BasicDecoder, BasicEncoder

T = TypeVar("T")


class DataClassPlistMixin(DataClassDictMixin):
    def to_plist(self) -> bytes:
        return plistlib.dumps(self.to_dict())

    @classmethod
    def from_plist(cls, data: bytes) -> Self:
        return cls.from_dict(plistlib.loads(data))


class PlistEncoder(BasicEncoder[T]):
    def __init__(self, shape_type: TypeForm[T]) -> None:
        super().__init__(shape_type, post_encoder_func=plistlib.dumps)


class PlistDecoder(BasicDecoder[T]):
    def __init__(self, shape_type: TypeForm[T]) -> None:
        super().__init__(shape_type, pre_decoder_func=plistlib.loads)


@dataclass
class Service(DataClassPlistMixin):
    host: str
    port: int


service = Service("localhost", 8080)
assert Service.from_plist(service.to_plist()) == service

encoder = PlistEncoder(list[Service])
decoder = PlistDecoder(list[Service])
assert decoder.decode(encoder.encode([service])) == [service]
```

To use another format, plug in its serializer and parser at the same
points. Match the mixin's input and output types to the library, such as
`str` for text or `bytes` for binary data.

If the format needs specific field representations, put the serialization
strategies in a [dialect](#/docs/dialects#define-a-dialect).

- **Codecs.** Pass `default_dialect=FormatDialect` to `BasicEncoder` and `BasicDecoder` in your constructors.
- **Mixins that wrap `to_dict()` and `from_dict()`.** Set `Config.dialect` for a model-wide default, or enable `ADD_DIALECT_SUPPORT` and pass `dialect=FormatDialect` from the wrapper methods to select it only for those calls. See [Selecting a dialect at call time](#/docs/dialects#select-a-dialect-at-call-time).
- **Mixins with generated format methods.** The built-in orjson mixin sets `dialect` in the `packer` and `unpacker` entries of its internal `__mashumaro_builder_params` hook. This makes the dialect the default for the generated format methods while ordinary dictionary conversion continues to use the model's configuration.

## Compatibility tests

For a durable contract, test exact representations in both directions:

```python
def test_user_wire_contract():
    wire = {"userId": 42, "displayName": "Alice"}
    model = APIUser(42, "Alice")

    assert APIUser.from_dict(wire) == model
    assert model.to_dict() == wire
```

Add fixtures from previous released versions, unknown keys/tags, missing optional fields, and boundary numeric/date values. Round-trip equality alone can miss an unintended but symmetrical wire-format change.
